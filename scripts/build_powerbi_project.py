"""Generate the StreamPulse Power BI Project (PBIP) in powerbi/.

Writes a semantic model (model.bim: Snowflake import queries, star-schema relationships,
DAX measures) and a 5-page report. Open powerbi/StreamPulse.pbip in Power BI Desktop,
sign in to Snowflake with your own login, then click Refresh.

    python scripts/build_powerbi_project.py [--account <account_identifier>]

The account defaults to $SNOWFLAKE_ACCOUNT (same variable as dbt).
"""
# ruff: noqa: E501  (DAX expressions and visual layouts read best on one line)
from __future__ import annotations

import argparse
import json
import os
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "powerbi"
NAME = "StreamPulse"
# Power BI built-in base theme, shipped in <NAME>.Report/StaticResources/SharedResources/BaseThemes/
BASE_THEME = "CY25SU11"

# --------------------------------------------------------------------------------------
# Semantic model
# --------------------------------------------------------------------------------------
# column name -> (model dataType, M type, format string or None)
INT = ("int64", "Int64.Type", "#,0")
DEC = ("double", "type number", "#,0.00")
TXT = ("string", "type text", None)
DATE = ("dateTime", "type date", "yyyy-mm-dd")
TS = ("dateTime", "type datetime", "yyyy-mm-dd hh:nn")
BOOL = ("boolean", "type logical", None)

TABLES: dict[str, dict] = {
    "FCT_DAILY_KPIS": {
        "KPI_DATE": DATE, "DAILY_ACTIVE_USERS": INT, "MONTHLY_ACTIVE_USERS_30D": INT,
        "DAU_MAU_RATIO": DEC, "SESSIONS": INT, "WATCH_HOURS": DEC, "AVG_SESSION_MINUTES": DEC,
        "COMPLETION_RATE": DEC, "REBUFFERING_RATE": DEC, "AVG_BUFFERING_SEC": DEC,
        "NEW_SIGNUPS": INT, "ACTIVE_PAID_SUBSCRIBERS": INT, "MRR": DEC, "CANCELLATIONS": INT,
    },
    "FCT_WATCH_SESSIONS": {
        "USER_ID": INT, "CONTENT_ID": INT, "DEVICE": TXT, "COUNTRY_CODE": TXT,
        "SESSION_STARTED_AT": TS, "SESSION_DATE": DATE, "WATCH_MINUTES": DEC,
        "COMPLETION_RATIO": DEC, "IS_COMPLETED": BOOL, "TOTAL_BUFFERING_MS": INT,
        "AVG_BITRATE_KBPS": DEC,
    },
    "DIM_USERS": {
        "USER_ID": INT, "COUNTRY_CODE": TXT, "CURRENT_PLAN": TXT, "IS_PAYING": BOOL,
        "SIGNUP_DATE": DATE, "SIGNUP_COHORT_MONTH": DATE, "AGE_BAND": TXT,
        "LIFETIME_SESSIONS": INT, "LIFETIME_WATCH_HOURS": DEC, "IS_ACTIVE_30D": BOOL,
    },
    "DIM_CONTENT": {
        "CONTENT_ID": INT, "TITLE": TXT, "CONTENT_TYPE": TXT, "GENRE": TXT,
        "RELEASE_YEAR": ("int64", "Int64.Type", "0"), "DURATION_MIN": INT, "LANGUAGE": TXT,
        "IS_ORIGINAL": BOOL,
    },
    "FCT_MONTHLY_CHURN": {
        "MONTH_START": ("dateTime", "type date", "yyyy-mm"), "SUBSCRIBERS_AT_START": INT,
        "CANCELLATIONS": INT, "NEW_SUBSCRIPTIONS": INT, "CHURN_RATE": DEC,
    },
}

# Columns added in Power Query (for the hour x weekday heatmap)
SESSION_EXTRA = [
    ("START_HOUR", "Time.Hour([SESSION_STARTED_AT])", INT),
    ("WEEKDAY_NUM", "Date.DayOfWeek([SESSION_STARTED_AT], Day.Monday) + 1", INT),
    ("WEEKDAY", 'Date.ToText(Date.From([SESSION_STARTED_AT]), [Format = "ddd", Culture = "en-US"])', TXT),
]

PCT, NUM, NUM1, MONEY = "0.0%", "#,0", "#,0.0", "\\$#,0"
MEASURES: dict[str, list[tuple[str, str, str]]] = {
    "FCT_DAILY_KPIS": [
        ("DAU (avg)", "AVERAGE ( FCT_DAILY_KPIS[DAILY_ACTIVE_USERS] )", NUM),
        ("MAU (30d)", "CALCULATE ( MAX ( FCT_DAILY_KPIS[MONTHLY_ACTIVE_USERS_30D] ), LASTDATE ( FCT_DAILY_KPIS[KPI_DATE] ) )", NUM),
        ("Stickiness (DAU/MAU)", "DIVIDE ( [DAU (avg)], [MAU (30d)] )", PCT),
        ("Daily Active Users", "SUM ( FCT_DAILY_KPIS[DAILY_ACTIVE_USERS] )", NUM),
        ("Monthly Active Users (30d)", "SUM ( FCT_DAILY_KPIS[MONTHLY_ACTIVE_USERS_30D] )", NUM),
        ("MRR (latest)", "CALCULATE ( MAX ( FCT_DAILY_KPIS[MRR] ), LASTDATE ( FCT_DAILY_KPIS[KPI_DATE] ) )", MONEY),
        ("MRR (daily)", "SUM ( FCT_DAILY_KPIS[MRR] )", MONEY),
        ("Paid Subscribers", "CALCULATE ( MAX ( FCT_DAILY_KPIS[ACTIVE_PAID_SUBSCRIBERS] ), LASTDATE ( FCT_DAILY_KPIS[KPI_DATE] ) )", NUM),
        ("Paid Subscribers (daily)", "SUM ( FCT_DAILY_KPIS[ACTIVE_PAID_SUBSCRIBERS] )", NUM),
        ("New Signups", "SUM ( FCT_DAILY_KPIS[NEW_SIGNUPS] )", NUM),
    ],
    "FCT_WATCH_SESSIONS": [
        ("Sessions", "COUNTROWS ( FCT_WATCH_SESSIONS )", NUM),
        ("Watch Hours", "SUM ( FCT_WATCH_SESSIONS[WATCH_MINUTES] ) / 60", NUM),
        ("Avg Session Minutes", "AVERAGE ( FCT_WATCH_SESSIONS[WATCH_MINUTES] )", NUM1),
        ("Completion Rate", "DIVIDE ( CALCULATE ( COUNTROWS ( FCT_WATCH_SESSIONS ), FCT_WATCH_SESSIONS[IS_COMPLETED] = TRUE () ), [Sessions] )", PCT),
        ("Unique Viewers", "DISTINCTCOUNT ( FCT_WATCH_SESSIONS[USER_ID] )", NUM),
        ("Rebuffering Rate", "DIVIDE ( CALCULATE ( COUNTROWS ( FCT_WATCH_SESSIONS ), FCT_WATCH_SESSIONS[TOTAL_BUFFERING_MS] > 2000 ), [Sessions] )", PCT),
        ("Avg Buffering Sec", "AVERAGE ( FCT_WATCH_SESSIONS[TOTAL_BUFFERING_MS] ) / 1000", "0.00"),
        ("Avg Bitrate (kbps)", "AVERAGE ( FCT_WATCH_SESSIONS[AVG_BITRATE_KBPS] )", NUM),
    ],
    "FCT_MONTHLY_CHURN": [
        ("Churn Rate (avg monthly)", "AVERAGE ( FCT_MONTHLY_CHURN[CHURN_RATE] )", "0.00%"),
    ],
    "DIM_USERS": [
        ("Paying Users", "CALCULATE ( COUNTROWS ( DIM_USERS ), DIM_USERS[IS_PAYING] = TRUE () )", NUM),
    ],
}

RELATIONSHIPS = [
    ("FCT_WATCH_SESSIONS", "USER_ID", "DIM_USERS", "USER_ID"),
    ("FCT_WATCH_SESSIONS", "CONTENT_ID", "DIM_CONTENT", "CONTENT_ID"),
    ("FCT_WATCH_SESSIONS", "SESSION_DATE", "Date", "Date"),
    ("FCT_DAILY_KPIS", "KPI_DATE", "Date", "Date"),
    ("FCT_MONTHLY_CHURN", "MONTH_START", "Date", "Date"),
]

DATE_DAX = """
ADDCOLUMNS (
    CALENDAR (
        DATE ( YEAR ( MIN ( FCT_DAILY_KPIS[KPI_DATE] ) ), MONTH ( MIN ( FCT_DAILY_KPIS[KPI_DATE] ) ), 1 ),
        EOMONTH ( MAX ( FCT_DAILY_KPIS[KPI_DATE] ), 0 )
    ),
    "Month", FORMAT ( [Date], "yyyy-mm" ),
    "Weekday", FORMAT ( [Date], "ddd" ),
    "Weekday Num", WEEKDAY ( [Date], 2 )
)""".strip()


def m_query(table: str, cols: dict, extra=()) -> list[str]:
    types = ", ".join(f'{{"{c}", {t[1]}}}' for c, t in cols.items())
    names = ", ".join(f'"{c}"' for c in cols)
    lines = [
        "let",
        "    Source = Snowflake.Databases(SnowflakeServer, SnowflakeWarehouse, [Role = \"STREAMPULSE_ROLE\"]),",
        "    Db = Source{[Name = \"STREAMPULSE\", Kind = \"Database\"]}[Data],",
        "    Marts = Db{[Name = \"MARTS\", Kind = \"Schema\"]}[Data],",
        f"    Tbl = Marts{{[Name = \"{table}\", Kind = \"Table\"]}}[Data],",
        f"    Selected = Table.SelectColumns(Tbl, {{{names}}}),",
        f"    Typed = Table.TransformColumnTypes(Selected, {{{types}}})" + ("," if extra else ""),
    ]
    prev = "Typed"
    for i, (name, expr, t) in enumerate(extra):
        step = f"Add{i}"
        sep = "," if i < len(extra) - 1 else ""
        lines.append(f"    {step} = Table.AddColumn({prev}, \"{name}\", each {expr}, {t[1]}){sep}")
        prev = step
    lines += ["in", f"    {prev}"]
    return lines


def column(name: str, t: tuple, **kw) -> dict:
    col = {"name": name, "dataType": t[0], "sourceColumn": name, "summarizeBy": "none"}
    if t[2]:
        col["formatString"] = t[2]
    col.update(kw)
    return col


def build_model(account: str) -> dict:
    tables = []
    for table, cols in TABLES.items():
        extra = SESSION_EXTRA if table == "FCT_WATCH_SESSIONS" else ()
        columns = [column(c, t) for c, t in cols.items()]
        for name, _, t in extra:
            kw = {"sortByColumn": "WEEKDAY_NUM"} if name == "WEEKDAY" else {}
            columns.append(column(name, t, **kw))
        tables.append({
            "name": table,
            "columns": columns,
            "partitions": [{
                "name": table, "mode": "import",
                "source": {"type": "m", "expression": m_query(table, cols, extra)},
            }],
            "measures": [
                {"name": n, "expression": e, "formatString": f} for n, e, f in MEASURES.get(table, [])
            ],
        })
    tables.append({
        "name": "Date",
        "dataCategory": "Time",
        "columns": [
            {"name": "Date", "dataType": "dateTime", "sourceColumn": "[Date]", "isNameInferred": True,
             "type": "calculatedTableColumn", "isKey": True, "formatString": "yyyy-mm-dd", "summarizeBy": "none"},
            {"name": "Month", "dataType": "string", "sourceColumn": "[Month]", "isNameInferred": True,
             "type": "calculatedTableColumn", "summarizeBy": "none"},
            {"name": "Weekday", "dataType": "string", "sourceColumn": "[Weekday]", "isNameInferred": True,
             "type": "calculatedTableColumn", "sortByColumn": "Weekday Num", "summarizeBy": "none"},
            {"name": "Weekday Num", "dataType": "int64", "sourceColumn": "[Weekday Num]", "isNameInferred": True,
             "type": "calculatedTableColumn", "formatString": "0", "summarizeBy": "none"},
        ],
        "partitions": [{"name": "Date", "mode": "import", "source": {"type": "calculated", "expression": DATE_DAX}}],
    })
    params = {
        "SnowflakeServer": f"{account.lower()}.snowflakecomputing.com",
        "SnowflakeWarehouse": "STREAMPULSE_WH",
    }
    expressions = [{
        "name": k, "kind": "m",
        "expression": f'"{v}" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]',
    } for k, v in params.items()]
    return {
        "compatibilityLevel": 1567,
        "model": {
            "culture": "en-US",
            "defaultPowerBIDataSourceVersion": "powerBI_V3",
            "sourceQueryCulture": "en-US",
            "dataAccessOptions": {"legacyRedirects": True, "returnErrorValuesAsNull": True},
            "tables": tables,
            "relationships": [
                {"name": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{a}.{b}->{c}.{d}")),
                 "fromTable": a, "fromColumn": b, "toTable": c, "toColumn": d}
                for a, b, c, d in RELATIONSHIPS
            ],
            "expressions": expressions,
            "annotations": [{"name": "__PBI_TimeIntelligenceEnabled", "value": "0"}],
        },
    }


# --------------------------------------------------------------------------------------
# Report (PBIR-Legacy report.json)
# --------------------------------------------------------------------------------------
def lit(v: str) -> dict:
    return {"expr": {"Literal": {"Value": v}}}


class Visual:
    """Builds one visual container. Fields are 'Table.Column' or 'Table.[Measure]'."""

    _n = 0

    def __init__(self, vtype, x, y, w, h, roles: dict[str, list[str]], title=None,
                 objects=None, order_by=None):
        Visual._n += 1
        self.vtype, self.pos = vtype, (x, y, w, h)
        self.roles, self.title, self.objects, self.order_by = roles, title, objects or {}, order_by

    @staticmethod
    def parse(field: str):
        table, prop = field.split(".", 1)
        is_measure = prop.startswith("[")
        return table, prop.strip("[]"), is_measure

    def to_container(self, z: int) -> dict:
        aliases, froms, selects, seen = {}, [], [], set()
        for fields in self.roles.values():
            for f in fields:
                table, prop, is_measure = self.parse(f)
                if table not in aliases:
                    aliases[table] = f"t{len(aliases)}"
                    froms.append({"Name": aliases[table], "Entity": table, "Type": 0})
                if f in seen:
                    continue
                seen.add(f)
                kind = "Measure" if is_measure else "Column"
                selects.append({kind: {"Expression": {"SourceRef": {"Source": aliases[table]}}, "Property": prop},
                                "Name": f"{table}.{prop}"})
        proto = {"Version": 2, "From": froms, "Select": selects}
        if self.order_by:
            table, prop, is_measure = self.parse(self.order_by)
            kind = "Measure" if is_measure else "Column"
            proto["OrderBy"] = [{"Direction": 2, "Expression": {
                kind: {"Expression": {"SourceRef": {"Source": aliases[table]}}, "Property": prop}}}]
        projections = {
            role: [{"queryRef": f"{self.parse(f)[0]}.{self.parse(f)[1]}"} for f in fields]
            for role, fields in self.roles.items()
        }
        for fields in projections.values():
            if fields:
                fields[0]["active"] = True
        x, y, w, h = self.pos
        single = {"visualType": self.vtype, "projections": projections, "prototypeQuery": proto,
                  "drillFilterOtherVisuals": True}
        if self.objects:
            single["objects"] = self.objects
        vc = {}
        if self.title:
            vc["title"] = [{"properties": {"show": lit("true"), "text": lit(f"'{self.title}'")}}]
        if vc:
            single["vcObjects"] = vc
        config = {"name": uuid.uuid4().hex[:20],
                  "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": z, "width": w, "height": h}}],
                  "singleVisual": single}
        return {"x": x, "y": y, "z": z, "width": w, "height": h,
                "config": json.dumps(config), "filters": "[]"}


class TextBox(Visual):
    def __init__(self, text, x, y, w, h, size="20pt"):
        super().__init__("textbox", x, y, w, h, {})
        self.text, self.size = text, size

    def to_container(self, z: int) -> dict:
        x, y, w, h = self.pos
        config = {"name": uuid.uuid4().hex[:20],
                  "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": z, "width": w, "height": h}}],
                  "singleVisual": {"visualType": "textbox", "drillFilterOtherVisuals": True, "objects": {
                      "general": [{"properties": {"paragraphs": [{"textRuns": [{
                          "value": self.text, "textStyle": {"fontWeight": "bold", "fontSize": self.size}}]}]}}]}}}
        return {"x": x, "y": y, "z": z, "width": w, "height": h, "config": json.dumps(config), "filters": "[]"}


def card(field, x, y, w=200, h=100):
    return Visual("card", x, y, w, h, {"Values": [field]})


def slicer(field, x, y, w, h=60, mode="Dropdown", title=None):
    return Visual("slicer", x, y, w, h, {"Values": [field]}, title=title,
                  objects={"data": [{"properties": {"mode": lit(f"'{mode}'")}}]})


def slicers(date_only=False):
    out = [slicer("Date.Date", 1000, 10, 270, 70, mode="Between", title="Date range")]
    if not date_only:
        out += [slicer("DIM_USERS.COUNTRY_CODE", 1000, 90, 270, title="Country"),
                slicer("FCT_WATCH_SESSIONS.DEVICE", 1000, 160, 270, title="Device"),
                slicer("DIM_USERS.CURRENT_PLAN", 1000, 230, 270, title="Plan")]
    return out


def pages() -> list[tuple[str, list[Visual]]]:
    k, s = "FCT_DAILY_KPIS", "FCT_WATCH_SESSIONS"
    overview = [
        TextBox("StreamPulse | Overview", 20, 10, 700, 50),
        card(f"{k}.[DAU (avg)]", 20, 70, 155), card(f"{k}.[MAU (30d)]", 182, 70, 155),
        card(f"{k}.[Stickiness (DAU/MAU)]", 344, 70, 155), card(f"{s}.[Watch Hours]", 506, 70, 155),
        card(f"{k}.[MRR (latest)]", 668, 70, 155), card(f"{k}.[Paid Subscribers]", 830, 70, 155),
        Visual("lineChart", 20, 190, 965, 260, {"Category": ["Date.Date"],
               "Y": [f"{k}.[Daily Active Users]", f"{k}.[Monthly Active Users (30d)]"]},
               title="Daily and monthly active users"),
        Visual("clusteredColumnChart", 20, 460, 965, 250, {"Category": ["Date.Date"], "Y": [f"{s}.[Watch Hours]"]},
               title="Watch hours per day"),
        *slicers(date_only=True),
    ]
    engagement = [
        TextBox("Engagement", 20, 10, 700, 50),
        card(f"{s}.[Sessions]", 20, 70, 230), card(f"{s}.[Unique Viewers]", 260, 70, 230),
        card(f"{s}.[Avg Session Minutes]", 500, 70, 230), card(f"{s}.[Completion Rate]", 740, 70, 245),
        Visual("clusteredBarChart", 20, 190, 400, 520, {"Category": [f"{s}.DEVICE"], "Y": [f"{s}.[Sessions]"]},
               title="Sessions by device"),
        Visual("pivotTable", 430, 190, 555, 520, {"Rows": [f"{s}.WEEKDAY"], "Columns": [f"{s}.START_HOUR"],
               "Values": [f"{s}.[Sessions]"]}, title="Sessions by weekday and hour of day"),
        *slicers(),
    ]
    content = [
        TextBox("Content", 20, 10, 700, 50),
        Visual("tableEx", 20, 70, 560, 640, {"Values": ["DIM_CONTENT.TITLE", "DIM_CONTENT.GENRE",
               f"{s}.[Watch Hours]", f"{s}.[Unique Viewers]", f"{s}.[Completion Rate]"]},
               title="Titles by watch hours", order_by=f"{s}.[Watch Hours]"),
        Visual("donutChart", 590, 70, 395, 300, {"Category": ["DIM_CONTENT.GENRE"], "Y": [f"{s}.[Watch Hours]"]},
               title="Watch hours by genre"),
        Visual("scatterChart", 590, 380, 395, 330, {"Category": ["DIM_CONTENT.TITLE"],
               "X": [f"{s}.[Unique Viewers]"], "Y": [f"{s}.[Completion Rate]"]},
               title="Reach vs completion (one dot per title)"),
        *slicers(),
    ]
    revenue = [
        TextBox("Revenue & churn", 20, 10, 700, 50),
        card(f"{k}.[MRR (latest)]", 20, 70, 230), card(f"{k}.[Paid Subscribers]", 260, 70, 230),
        card("FCT_MONTHLY_CHURN.[Churn Rate (avg monthly)]", 500, 70, 230), card(f"{k}.[New Signups]", 740, 70, 245),
        Visual("lineChart", 20, 190, 480, 260, {"Category": ["Date.Date"], "Y": [f"{k}.[MRR (daily)]"]},
               title="MRR trend"),
        Visual("clusteredColumnChart", 510, 190, 475, 260, {"Category": ["FCT_MONTHLY_CHURN.MONTH_START"],
               "Y": ["FCT_MONTHLY_CHURN.[Churn Rate (avg monthly)]"]}, title="Churn rate by month"),
        Visual("clusteredColumnChart", 20, 460, 480, 250, {"Category": ["DIM_USERS.CURRENT_PLAN"],
               "Y": ["DIM_USERS.[Paying Users]"]}, title="Paying users by plan"),
        Visual("clusteredBarChart", 510, 460, 475, 250, {"Category": ["DIM_USERS.COUNTRY_CODE"],
               "Y": ["DIM_USERS.[Paying Users]"]}, title="Paying users by country"),
        slicer("Date.Date", 1000, 10, 270, 70, mode="Between", title="Date range"),
        slicer("DIM_USERS.COUNTRY_CODE", 1000, 90, 270, title="Country"),
        slicer("DIM_USERS.CURRENT_PLAN", 1000, 160, 270, title="Plan"),
    ]
    qoe = [
        TextBox("Quality of experience", 20, 10, 700, 50),
        card(f"{s}.[Rebuffering Rate]", 20, 70, 310), card(f"{s}.[Avg Buffering Sec]", 340, 70, 310),
        card(f"{s}.[Avg Bitrate (kbps)]", 660, 70, 325),
        Visual("clusteredBarChart", 20, 190, 480, 520, {"Category": [f"{s}.DEVICE"], "Y": [f"{s}.[Avg Bitrate (kbps)]"]},
               title="Average bitrate by device"),
        Visual("clusteredBarChart", 510, 190, 475, 520, {"Category": [f"{s}.DEVICE"], "Y": [f"{s}.[Rebuffering Rate]"]},
               title="Rebuffering rate by device"),
        *slicers(),
    ]
    return [("Overview", overview), ("Engagement", engagement), ("Content", content),
            ("Revenue & churn", revenue), ("Quality of experience", qoe)]


def build_report() -> dict:
    sections = []
    for i, (title, visuals) in enumerate(pages()):
        sections.append({
            "id": i, "name": f"ReportSection{i}", "displayName": title, "displayOption": 1,
            "width": 1280, "height": 720, "ordinal": i, "filters": "[]", "config": "{}",
            "visualContainers": [v.to_container(z * 1000) for z, v in enumerate(visuals)],
        })
    theme_version = {"visual": "2.4.0", "report": "3.0.0", "page": "2.3.0"}
    config = {"version": "5.68",
              "themeCollection": {"baseTheme": {"name": BASE_THEME, "version": theme_version, "type": 2}},
              "activeSectionIndex": 0, "defaultDrillFilterOtherVisuals": True,
              "settings": {"useNewFilterPaneExperience": True, "allowChangeFilterTypes": True,
                           "useStylableVisualContainerHeader": True, "useDefaultAggregateDisplayName": True}}
    return {"id": 0, "resourcePackages": [{"resourcePackage": {
                "name": "SharedResources", "type": 2, "disabled": False,
                "items": [{"type": 202, "path": f"BaseThemes/{BASE_THEME}.json", "name": BASE_THEME}]}}],
            "sections": sections, "config": json.dumps(config), "layoutOptimization": 0}


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, indent=2)
    path.write_text(text, encoding="utf-8", newline="\r\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--account",
        default=os.environ.get("SNOWFLAKE_ACCOUNT", "YOUR_ACCOUNT"),
        help="Snowflake account identifier (default: $SNOWFLAKE_ACCOUNT)",
    )
    args = ap.parse_args()

    sm, rp = ROOT / f"{NAME}.SemanticModel", ROOT / f"{NAME}.Report"
    write(ROOT / f"{NAME}.pbip", {"version": "1.0", "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
                                  "settings": {"enableAutoRecovery": True}})
    write(sm / "definition.pbism", {"version": "1.0", "settings": {}})
    write(sm / "model.bim", build_model(args.account))
    write(rp / "definition.pbir", {"version": "1.0",
                                   "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}})
    write(rp / "report.json", build_report())
    write(ROOT / ".gitignore", "**/.pbi/localSettings.json\n**/.pbi/cache.abf\n")
    print(f"Wrote Power BI project to {ROOT}")


if __name__ == "__main__":
    main()
