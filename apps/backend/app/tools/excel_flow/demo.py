"""Demo fixture: a realistic sales workbook plus a 9-node workflow over it.

Everything is deterministic (no randomness) so the same run always produces the
same numbers — which is what makes it usable as a test fixture and as a demo you
can narrate in an interview.
"""

import os
from typing import List

from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.excel_io import write_workbook
from app.engine.models import Step, StepEdge, Workpaper

REGIONS = ["North", "South", "East", "West"]
REPS = {
    "North": ["A. Okafor", "L. Chen"],
    "South": ["M. Silva", "R. Patel"],
    "East": ["S. Novak", "T. Garcia"],
    "West": ["J. Kim", "D. Haas"],
}
PRODUCTS = [
    ("Widget", "Hardware", 10.0, 42.0),
    ("Gadget", "Hardware", 25.0, 96.0),
    ("Doohickey", "Accessory", 6.5, 18.0),
]
# Half-year revenue targets, scaled so attainment lands either side of 100% —
# a demo where every bar is 4% or every bar is 300% teaches nothing.
TARGETS = {"North": 8_900.0, "South": 9_600.0, "East": 8_400.0, "West": 9_000.0}


def _sales_rows() -> List[dict]:
    rows = []
    order = 1000
    for month in range(1, 7):                      # Jan..Jun
        for r_idx, region in enumerate(REGIONS):
            for p_idx, (product, _cat, price, _) in enumerate(PRODUCTS):
                order += 1
                units = 18 + ((month * 7 + r_idx * 11 + p_idx * 5) % 40)
                discount = [0.0, 0.05, 0.10][(month + p_idx) % 3]
                rows.append({
                    "order_id": f"SO-{order}",
                    "order_month": f"2026-{month:02d}",
                    "region": region,
                    "rep": REPS[region][(month + p_idx) % 2],
                    "product": product,
                    "units": units,
                    "unit_price": price,
                    "discount": discount,
                })
    # two zero-unit rows: the filter node has something real to remove
    rows.append({
        "order_id": "SO-9001", "order_month": "2026-06", "region": "North",
        "rep": "L. Chen", "product": "Widget", "units": 0,
        "unit_price": 42.0, "discount": 0.0,
    })
    rows.append({
        "order_id": "SO-9002", "order_month": "2026-06", "region": "West",
        "rep": "J. Kim", "product": "Gadget", "units": 0,
        "unit_price": 96.0, "discount": 0.10,
    })
    return rows


def sample_workbook_bytes() -> bytes:
    sales = _sales_rows()
    targets = [{"region": r, "annual_target": TARGETS[r]} for r in REGIONS]
    products = [
        {"product": name, "category": cat, "unit_cost": cost, "list_price": price}
        for name, cat, cost, price in PRODUCTS
    ]
    return write_workbook(
        [("Sales", sales), ("Targets", targets), ("Products", products)],
        title="Baseplate demo workbook",
    )


SAMPLES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "samples")


def ensure_sample_file(files_dir: str) -> str:
    """Place demo-sales.xlsx in the uploads dir.

    Prefers the copy committed under samples/ so the file a user downloads from
    the repo is byte-identical to the one the demo runs against.
    """
    os.makedirs(files_dir, exist_ok=True)
    path = os.path.join(files_dir, "demo-sales.xlsx")
    if os.path.exists(path):
        return path

    committed = os.path.join(SAMPLES_DIR, "demo-sales.xlsx")
    if os.path.exists(committed):
        with open(committed, "rb") as src, open(path, "wb") as dst:
            dst.write(src.read())
    else:
        with open(path, "wb") as fh:
            fh.write(sample_workbook_bytes())
    return path


DEMO_DAG = [
    # (key, type, name, config, x, y, inputs)
    ("sales", "load_excel", "Load Sales",
     {"file_ref": "demo-sales.xlsx", "sheet": "Sales"}, 40, 60, []),
    ("targets", "load_excel", "Load Targets",
     {"file_ref": "demo-sales.xlsx", "sheet": "Targets"}, 40, 320, []),
    ("clean", "filter_rows", "Drop zero-unit orders",
     {"logic": "AND", "conditions": [{"field": "units", "operator": "gt", "value": 0}]},
     320, 60, [("sales", "default", "default")]),
    ("revenue", "formula", "Revenue per order",
     {"target_column": "revenue",
      "expression": "{units} * {unit_price} * (1 - {discount})"},
     600, 60, [("clean", "default", "default")]),
    ("by_region", "aggregate", "Revenue by region",
     {"group_by": ["region"],
      "aggregations": [
          {"field": "revenue", "function": "sum", "alias": "revenue"},
          {"field": "order_id", "function": "count", "alias": "orders"},
      ]},
     880, 60, [("revenue", "default", "default")]),
    ("joined", "join", "Attach targets",
     {"how": "left", "left_on": "region", "right_on": "region"},
     1160, 160, [("by_region", "default", "left"), ("targets", "default", "right")]),
    ("attainment", "formula", "Attainment %",
     {"target_column": "attainment_pct",
      "expression": "ROUND({revenue} / {annual_target} * 100, 1)"},
     1440, 160, [("joined", "default", "default")]),
    ("quality", "validate", "Check results",
     {"rules": [
         {"field": "region", "check": "not_null"},
         {"field": "revenue", "check": "positive"},
         {"field": "attainment_pct", "check": "not_null"},
     ]},
     1720, 160, [("attainment", "default", "data")]),
    ("export", "export_excel", "Export workbook",
     {"sheet_name": "Regional performance", "filename": "regional-performance.xlsx"},
     2000, 160, [("quality", "default", "default")]),
]


async def create_demo_workpaper(session: AsyncSession, files_dir: str, owner: str) -> Workpaper:
    ensure_sample_file(files_dir)

    workpaper = Workpaper(
        name="Regional revenue vs target",
        description=(
            "Demo DAG: load two sheets from one workbook, drop zero-unit orders, "
            "compute revenue, aggregate by region, join targets, compute attainment, "
            "validate and export."
        ),
        owner=owner,
        status="draft",
    )
    session.add(workpaper)
    await session.flush()

    by_key = {}
    for key, step_type, name, config, x, y, _inputs in DEMO_DAG:
        step = Step(
            workpaper_id=workpaper.id,
            step_type=step_type,
            name=name,
            config=config,
            position_x=float(x),
            position_y=float(y),
            status="pending",
        )
        session.add(step)
        await session.flush()
        by_key[key] = step

    for key, _type, _name, _config, _x, _y, inputs in DEMO_DAG:
        for source_key, output_key, input_key in inputs:
            session.add(
                StepEdge(
                    workpaper_id=workpaper.id,
                    source_step_id=by_key[source_key].id,
                    target_step_id=by_key[key].id,
                    output_key=output_key,
                    input_key=input_key,
                )
            )

    await session.flush()
    return workpaper
