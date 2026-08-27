"""
Pure layout math ported from GridFlock's segmentation/filler/padding logic.

Port of selected functions in `vendor/gridflock/gridflock.scad`, names
mirroring the source 1:1 where a direct equivalent exists. This is a
DELIBERATELY SCOPED port -- see `validate_supported()` and
docs/brep-architecture.md's baseplate section for the exact boundary. The
production config (`config/billconch-50mm-v1.toml`) uses only a subset of
GridFlock's very large feature surface (no puzzle connectors, click
latches, magnets, thumbscrews, vertical screws, stacked printing, or plate
walls); everything outside that subset raises `NotImplementedError` naming
the offending parameter, rather than silently building wrong geometry.

Two segmentation algorithms exist in the source: `plan_axis_ideal` (ported
faithfully, fully general) for X, and a Y axis that GridFlock always runs
through `plan_axis_staggered` (not ported). Tracing `plan_axis_staggered`
against `plan_axis_incremental_vars`'s early-return
(`cumulated[len(trace)] + start_padding_norm + end_padding_norm <=
bed_norm`) shows it degenerates to a single identical segment whenever the
axis fits one bed-sized segment -- true for this drawer's Y axis. This port
implements exactly that single-segment fast path
(`plan_axis_single_or_raise`) and raises if a future config's Y axis would
actually need multiple segments, rather than guessing at the staggering
logic that exists specifically to avoid 4-way corner intersections between
segments.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

_FILLER_NONE = 0
_FILLER_INTEGER = 1
_FILLER_DYNAMIC = 2

# What this port supports -- every one of these params must equal this
# value (or be absent, see _GRIDFLOCK_DEFAULT_OVERRIDES below) or
# validate_supported() raises.
_REQUIRED = {
    "magnets": False,
    "click": False,
    "connector_intersection_puzzle": False,
    "connector_edge_puzzle": False,
    "thumbscrews": False,
    "vertical_screw_plate_corners": False,
    "vertical_screw_plate_edges": False,
    "vertical_screw_segment_corners": False,
    "vertical_screw_segment_edges": False,
    "vertical_screw_other": False,
    "stacked_print": False,
    "plate_wall_thickness": [0, 0, 0, 0],
    "x_segment_algorithm": 0,
    "cell_override": "",
    "test_pattern": 0,
    "solid_base": 0,
    "top_slice": 0,
    "y_row_count_first": [0, 0],
    "x_column_count_first": 0,
}

# Where GridFlock's own declared default (vendor/gridflock/gridflock.scad)
# differs from what this port requires: used as the params.get() fallback,
# so a config that OMITS one of these keys is checked against what
# GridFlock would actually do, not silently treated as already-safe.
# connector_intersection_puzzle defaults ON in GridFlock; every other
# _REQUIRED key's GridFlock default already matches _REQUIRED.
_GRIDFLOCK_DEFAULT_OVERRIDES = {
    "connector_intersection_puzzle": True,
}


def validate_supported(params: dict) -> None:
    """Raise NotImplementedError naming the first unsupported parameter
    found, checked against GridFlock's own default when a config omits it.
    """
    for key, required_value in _REQUIRED.items():
        fallback = _GRIDFLOCK_DEFAULT_OVERRIDES.get(key, required_value)
        value = params.get(key, fallback)
        if value != required_value:
            raise NotImplementedError(
                f"brep/baseplate.py does not support {key}={value!r} "
                f"(only {required_value!r} is implemented). This is a "
                "deliberately scoped port -- see docs/brep-architecture.md."
            )
    filler_x = params.get("filler_x", _FILLER_INTEGER)
    filler_y = params.get("filler_y", _FILLER_INTEGER)
    for axis, mode in (("filler_x", filler_x), ("filler_y", filler_y)):
        if mode not in (_FILLER_NONE, _FILLER_INTEGER):
            raise NotImplementedError(
                f"brep/baseplate.py does not support {axis}={mode!r} "
                f"(Dynamic filler mode 2 is not implemented; only None=0 "
                "and Integer fraction=1 are)."
            )


def cumulate(trace: list[float]) -> list[float]:
    """Running sum, len(trace)+1 entries starting at 0. Port of `cumulate()`."""
    out = [0.0]
    acc = 0.0
    for v in trace:
        acc += v
        out.append(acc)
    return out


def cell_axis_position(dimension: float, size: float, trace: list[float], padding_start: float, index: int) -> float:
    """Center position of cell `index` along one axis, in the segment's own
    local coordinate system (segment centered at the origin). Port of
    `cell_axis_position()`.
    """
    cumulated = cumulate(trace)
    if index < 0:
        start_pos_norm = float(index)
    elif index >= len(trace):
        start_pos_norm = cumulated[len(trace)] + (index - len(trace))
    else:
        start_pos_norm = cumulated[index]
    own_size_norm = 1.0 if (index < 0 or index >= len(trace)) else trace[index]
    return -size / 2 + padding_start + (start_pos_norm + own_size_norm / 2) * dimension


def navigate_cell_position(
    cell_dims: tuple[float, float],
    size: tuple[float, float],
    trace_x: list[float],
    trace_y: list[float],
    padding: tuple[float, float, float, float],
    index: tuple[int, int],
) -> tuple[float, float]:
    """Center position of cell `index` in the segment's local XY, both axes.
    Port of `navigate_cell()`. `padding` is (N, E, S, W).
    """
    return (
        cell_axis_position(cell_dims[0], size[0], trace_x, padding[3], index[0]),  # WEST
        cell_axis_position(cell_dims[1], size[1], trace_y, padding[2], index[1]),  # SOUTH
    )


def compute_global_trace_fraction(integer_fraction: float, length_norm: float) -> list[float]:
    """Port of `compute_global_trace_fraction()`."""
    scaled = math.floor(length_norm * integer_fraction)
    whole = math.floor(scaled / integer_fraction)
    part = scaled - whole * integer_fraction
    return [1.0] * int(whole) + [1.0 / integer_fraction] * int(part)


def compute_global_trace(mode: int, integer_fraction: float, minimum_size_norm: float, length_norm: float) -> list[float]:
    """Port of `compute_global_trace()`. Only NONE (0) and INTEGER (1) modes
    are implemented -- call `validate_supported()` first.
    """
    if mode == _FILLER_NONE:
        return [1.0] * math.floor(length_norm)
    if mode == _FILLER_INTEGER:
        return compute_global_trace_fraction(integer_fraction, length_norm)
    raise NotImplementedError(f"filler mode {mode} (Dynamic) is not implemented")


def segments_per_axis(trace: list[float], bed_norm: float, start_padding_norm: float = 0.0, end_padding_norm: float = 0.0) -> int:
    """Port of `segments_per_axis()`."""
    segment_i = 0
    segment_size = start_padding_norm
    last_i, last_size = segment_i, segment_size
    for i in range(len(trace)):
        last_i, last_size = segment_i, segment_size
        begin_new = segment_size + trace[i] > bed_norm
        segment_i = segment_i + (1 if begin_new else 0)
        segment_size = (0.0 if begin_new else segment_size) + trace[i]
    split_last = last_size + trace[-1] + end_padding_norm > bed_norm
    return last_i + (2 if split_last else 1)


def plan_axis_ideal(trace: list[float], bed_norm: float, start_padding_norm: float = 0.0, end_padding_norm: float = 0.0) -> list[int]:
    """Cells-per-segment for an even, minimal-segment-count split. Port of
    `plan_axis_ideal()`.
    """
    cumulated = cumulate(trace)
    total_size = cumulated[len(trace)] + start_padding_norm + end_padding_norm
    segment_count = segments_per_axis(trace, bed_norm, start_padding_norm, end_padding_norm)
    avg_segment_size = total_size / segment_count
    assignments = []
    for i in range(len(trace)):
        center = cumulated[i] + trace[i] / 2 + start_padding_norm
        norm_ix = center / avg_segment_size
        idx = norm_ix - 1 if (norm_ix % 1) == 0 else math.floor(norm_ix)
        assignments.append(int(idx))
    return [assignments.count(k) for k in range(segment_count)]


def plan_axis_single_or_raise(trace: list[float], bed_norm: float, start_padding_norm: float = 0.0, end_padding_norm: float = 0.0) -> list[int]:
    """The Y-axis fast path this port implements instead of
    `plan_axis_staggered()` -- see module docstring. Returns a single-
    segment plan (`[len(trace)]`) when the axis fits one bed-sized segment,
    raises otherwise.
    """
    cumulated = cumulate(trace)
    total = cumulated[len(trace)] + start_padding_norm + end_padding_norm
    if total > bed_norm:
        raise NotImplementedError(
            f"this axis needs multiple segments ({total} > {bed_norm} bed-normalized units), "
            "which needs GridFlock's plan_axis_staggered -- not implemented by this port "
            "(only a single-segment Y axis is supported; see docs/brep-architecture.md)."
        )
    return [len(trace)]


@dataclass(frozen=True)
class SegmentPlan:
    index: tuple[int, int]  # (segix, segiy) -- segiy is always 0 in this port
    size: tuple[float, float]  # this segment's own [x, y] size, mm
    trace_x: list[float]
    trace_y: list[float]
    padding: tuple[float, float, float, float]  # N, E, S, W, mm
    connector: tuple[bool, bool, bool, bool]  # N, E, S, W -- true = abuts another segment
    position: tuple[float, float]  # segment center, mm
    global_segment_index: int


@dataclass(frozen=True)
class BaseplatePlan:
    segments: list[SegmentPlan]
    global_trace_x: list[float]
    global_trace_y: list[float]


def plan_baseplate(params: dict, segment_gap: float) -> BaseplatePlan:
    """Port of `main()`'s orchestration, restricted to this port's scope
    (single-segment Y, `plan_axis_ideal` for X). `segment_gap` is
    GridFlock's own `_segment_gap` constant (parsed by
    `gridflock_constants`, not hand-transcribed).
    """
    validate_supported(params)

    cell_dims = tuple(params.get("BASEPLATE_DIMENSIONS", [50, 50]))
    plate_size = tuple(params["plate_size"])
    bed_size = tuple(params["bed_size"])
    filler_x = params.get("filler_x", 1)
    filler_y = params.get("filler_y", 1)
    filler_fraction = tuple(params.get("filler_fraction", [2, 2]))
    filler_minimum_size = tuple(params.get("filler_minimum_size", [15, 15]))
    alignment = tuple(params.get("alignment", [0.5, 0.5]))
    edge_adjust = tuple(params.get("edge_adjust", [0, 0, 0, 0]))  # N, E, S, W

    global_trace_x = compute_global_trace(filler_x, filler_fraction[0], filler_minimum_size[0] / cell_dims[0], plate_size[0] / cell_dims[0])
    global_trace_y = compute_global_trace(filler_y, filler_fraction[1], filler_minimum_size[1] / cell_dims[1], plate_size[1] / cell_dims[1])
    trace_cum_x = cumulate(global_trace_x)
    trace_cum_y = cumulate(global_trace_y)

    plate_padding_sum = (
        plate_size[0] - trace_cum_x[len(global_trace_x)] * cell_dims[0],
        plate_size[1] - trace_cum_y[len(global_trace_y)] * cell_dims[1],
    )
    # N, E, S, W, mm -- plate_wall_thickness is guarded to [0,0,0,0], so
    # dropped from this sum (the source adds it unconditionally, but it's
    # always zero in-scope).
    plate_padding = (
        plate_padding_sum[1] * (1 - alignment[1]) + edge_adjust[0],  # NORTH
        plate_padding_sum[0] * (1 - alignment[0]) + edge_adjust[1],  # EAST
        plate_padding_sum[1] * alignment[1] + edge_adjust[2],        # SOUTH
        plate_padding_sum[0] * alignment[0] + edge_adjust[3],        # WEST
    )
    # connector_margin is 0 in-scope: both puzzle-connector types are
    # guarded false, and that's the only thing that makes it nonzero.
    bed_norm = (bed_size[0] / cell_dims[0], bed_size[1] / cell_dims[1])
    start_padding_norm = (plate_padding[3] / cell_dims[0], plate_padding[2] / cell_dims[1])  # WEST, SOUTH
    end_padding_norm = (plate_padding[1] / cell_dims[0], plate_padding[0] / cell_dims[1])  # EAST, NORTH

    plan_x = plan_axis_ideal(global_trace_x, bed_norm[0], start_padding_norm[0], end_padding_norm[0])
    plan_y = plan_axis_single_or_raise(global_trace_y, bed_norm[1], start_padding_norm[1], end_padding_norm[1])
    plan_x_cum = cumulate([float(n) for n in plan_x])

    def segment_padding(segix: int) -> tuple[float, float, float, float]:
        # segiy is always 0 and len(plan_y) - 1 == 0, so N and S both apply.
        return (
            plate_padding[0],  # NORTH
            plate_padding[1] if segix == len(plan_x) - 1 else 0.0,  # EAST
            plate_padding[2],  # SOUTH
            plate_padding[3] if segix == 0 else 0.0,  # WEST
        )

    def cells_before(segix: int) -> tuple[float, float]:
        return (trace_cum_x[int(plan_x_cum[segix])], 0.0)  # Y is always the full trace's start, 0

    all_size_x = plate_padding[3] + plate_padding[1] + trace_cum_x[len(global_trace_x)] * cell_dims[0] + (len(plan_x) - 1) * segment_gap
    all_size_y = plate_padding[2] + plate_padding[0] + trace_cum_y[len(global_trace_y)] * cell_dims[1]  # single Y segment: no gap term

    segments = []
    for segix in range(len(plan_x)):
        pad = segment_padding(segix)
        before = cells_before(segix)
        after_x = trace_cum_x[int(plan_x_cum[segix + 1])]
        size_x = pad[3] + pad[1] + (after_x - before[0]) * cell_dims[0]
        size_y = pad[2] + pad[0] + trace_cum_y[len(global_trace_y)] * cell_dims[1]  # full Y trace, single segment

        # NOTE: uses the GLOBAL plate_padding[WEST], not this segment's own
        # `pad[3]` (which is 0 for every non-west segment) -- matches the
        # source's `(segi.x != 0 ? plate_padding[_WEST] : 0)` exactly.
        pos_x = -all_size_x / 2 + before[0] * cell_dims[0] + (plate_padding[3] if segix != 0 else 0.0) + size_x / 2 + segix * segment_gap
        pos_y = -all_size_y / 2 + size_y / 2  # simplifies to 0 for a single Y segment (see module docstring)

        connector = (
            False,  # NORTH: single Y segment, always a true plate edge
            segix != len(plan_x) - 1,  # EAST
            False,  # SOUTH
            segix != 0,  # WEST
        )

        trace_x_slice = global_trace_x[int(plan_x_cum[segix]) : int(plan_x_cum[segix + 1])]

        segments.append(
            SegmentPlan(
                index=(segix, 0),
                size=(size_x, size_y),
                trace_x=trace_x_slice,
                trace_y=global_trace_y,
                padding=pad,
                connector=connector,
                position=(pos_x, pos_y),
                global_segment_index=segix,
            )
        )

    return BaseplatePlan(segments=segments, global_trace_x=global_trace_x, global_trace_y=global_trace_y)


if __name__ == "__main__":
    import sys
    import tomllib
    from pathlib import Path

    from gridflock_constants import load_gridflock_constants

    repo = Path(__file__).resolve().parent.parent
    with open(repo / "config" / "billconch-50mm-v1.toml", "rb") as f:
        doc = tomllib.load(f)
    params: dict = {}
    for section, value in doc.items():
        if section in ("meta", "floor_magnets"):
            continue
        if isinstance(value, dict):
            params.update(value)
        else:
            params[section] = value

    gc = load_gridflock_constants(repo / "vendor")
    plan = plan_baseplate(params, gc.segment_gap)

    print(f"global_trace_x = {plan.global_trace_x} (sum={sum(plan.global_trace_x)})")
    print(f"global_trace_y = {plan.global_trace_y} (sum={sum(plan.global_trace_y)})")
    for seg in plan.segments:
        print(f"segment {seg.global_segment_index}: trace_x={seg.trace_x} "
              f"padding(N,E,S,W)={seg.padding} connector(N,E,S,W)={seg.connector} "
              f"position={seg.position}")

    # Cross-checked by hand against the config's own documented numbers
    # (config/billconch-50mm-v1.toml's comments: 333.252 x 197.50mm final
    # footprint, N/S/E/W padding of 15/7.5/16.626/16.626, 2 X segments).
    errors = []

    def check(label, got, expected, tol=1e-6):
        if abs(got - expected) > tol:
            print(f"MISMATCH: {label} = {got}, expected {expected}", file=sys.stderr)
            errors.append(label)

    check("sum(global_trace_x)", sum(plan.global_trace_x), 6.0)
    check("sum(global_trace_y)", sum(plan.global_trace_y), 3.5)
    if plan.global_trace_y[-1] != 0.5:
        print(f"MISMATCH: global_trace_y should end in a 0.5 half-row, got {plan.global_trace_y}", file=sys.stderr)
        errors.append(True)
    if len(plan.segments) != 2:
        print(f"MISMATCH: expected 2 X segments, got {len(plan.segments)}", file=sys.stderr)
        errors.append(True)
    else:
        check("segment[0].padding[N]", plan.segments[0].padding[0], 15.0)
        check("segment[0].padding[S]", plan.segments[0].padding[2], 7.5)
        check("segment[0].padding[W]", plan.segments[0].padding[3], 16.626)
        check("segment[1].padding[E]", plan.segments[1].padding[1], 16.626)
        check("segment[0].position.x", plan.segments[0].position[0], -88.313, tol=1e-3)
        check("segment[1].position.x", plan.segments[1].position[0], 88.313, tol=1e-3)
        check("segment[0].position.y", plan.segments[0].position[1], 0.0)
        check("segment[1].position.y", plan.segments[1].position[1], 0.0)
        if plan.segments[0].connector != (False, True, False, False):
            print(f"MISMATCH: segment[0].connector = {plan.segments[0].connector}, expected (F,T,F,F)", file=sys.stderr)
            errors.append(True)
        if plan.segments[1].connector != (False, False, False, True):
            print(f"MISMATCH: segment[1].connector = {plan.segments[1].connector}, expected (F,F,F,T)", file=sys.stderr)
            errors.append(True)

    sys.exit(0 if not errors else 1)
