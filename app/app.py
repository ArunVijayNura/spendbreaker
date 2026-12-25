"""SpendBreaker demo.  streamlit run app/app.py"""

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spendbreaker.guard import Guard, Hour, Policy  # noqa: E402
from spendbreaker.simulate import CAMPAIGNS, INCIDENTS, SETUPS, Scenario, profit, run  # noqa: E402

COLOR = {"With SpendBreaker": "#257de0", "AI bidder alone": "#f47230", "With budget caps": "#00b894"}
st.set_page_config(page_title="SpendBreaker", page_icon="🔌", layout="wide")
st.title("🔌 SpendBreaker")
st.markdown("**A circuit breaker for ad budgets.** AI bidders trust the numbers they are given. This checks the numbers first.")
st.caption("A simulated ad account: four campaigns, 28 days, made-up numbers. Not real advertiser data.")
drill, ask, results = st.tabs(["Break something", "Be the AI agent", "Average results"])


@st.cache_data(show_spinner="Running 28 days, three ways…", max_entries=200)
def drill_runs(incident: str, campaign: str, days: int, seed: int) -> dict:
    return {name: run(Scenario(incident, campaign, days=days), policy, seed)[0] for name, policy in SETUPS.items()}


with drill:
    a, b, c, d = st.columns(4)
    incident = a.selectbox("What breaks on day 14?", [k for k in INCIDENTS if k != "none"], format_func=INCIDENTS.get)
    campaign = b.selectbox("Which campaign?", list(CAMPAIGNS), index=2)
    days = c.slider("Days until someone fixes it", 1, 10, 7)
    seed = d.number_input("Account number (random seed)", 1, 9999, 1000)
    runs = drill_runs(incident, campaign, days, int(seed))

    cols = st.columns(3)
    for col, name in zip(cols, SETUPS, strict=True):
        df = runs[name]
        spent = f"${df['spend'].sum():,.0f} spent"
        col.metric(f"{name}: profit in 28 days", f"${profit(df):,.0f}", spent, delta_color="off", delta_arrow="off")

    fig = go.Figure()
    fig.add_vrect(x0=14, x1=14 + days, fillcolor="#efefef", line_width=0, layer="below",
                  annotation_text=INCIDENTS[incident], annotation_position="top left", annotation_font_color="#666666")
    for name, df in runs.items():
        one = df[df["campaign"] == campaign]
        fig.add_scatter(x=one["hour"] / 24, y=one["budget"], name=name, mode="lines",
                        line={"width": 2, "color": COLOR[name], "shape": "hv"}, hovertemplate="$%{y:,.0f}")
    fig.update_layout(title=f"{campaign}: daily budget set by the AI bidder", height=400, hovermode="x unified", plot_bgcolor="#ffffff",
                      font_color="#191919", legend={"orientation": "h", "y": -0.18}, margin={"l": 10, "r": 10, "t": 50, "b": 10})
    fig.update_xaxes(title="Day", showgrid=False, linecolor="#c2c2c2", range=[0, 28])
    fig.update_yaxes(title="Daily budget ($)", gridcolor="#e7e7e7", rangemode="tozero")
    st.plotly_chart(fig, width="stretch")
    why = {
        "double": "Every sale is reported twice, so cost per sale looks half price. The bidder does what it was told: it spends more.",
        "loss": "Sales still happen, but the platform can't see them. The bidder thinks a good campaign has died and starves it.",
        "page": "Clicks still cost money, but few people can buy. The numbers are correct, and the news is bad.",
    }
    st.info(why[incident])
    with st.expander("See the daily numbers"):
        table = runs["With SpendBreaker"].query("campaign == @campaign").assign(day=lambda x: x["hour"] // 24)
        st.dataframe(table.groupby("day").agg(budget=("budget", "last"), spend=("spend", "sum"), clicks=("clicks", "sum"),
                     platform_conversions=("reported", "sum"), real_orders=("orders", "sum"), breaker=("health", "last")).round(0),
                     width="stretch")

with ask:
    st.markdown("You are the AI agent. Ask for more money and see what the guard says.")
    a, b, c = st.columns(3)
    now = a.number_input("Today's daily budget ($)", 100, 5000, 500, 50)
    want = b.number_input("Budget you ask for ($)", 0, 10000, 900, 50)
    state = c.selectbox("Last 24 hours", ["Everything normal", "Platform shows double the real orders", "Clicks, but no orders"])
    guard = Guard({"Yours": float(now)}, Policy(expected_match=1.0, monthly_cap=1e9))
    normal = Hour(now / 24, 40, 2, 2)
    hours = {"Everything normal": normal, "Platform shows double the real orders": Hour(now / 24, 40, 4, 2),
             "Clicks, but no orders": Hour(now / 24, 40, 0, 0)}
    for i in range(144):
        guard.record_hour({"Yours": normal if i < 120 else hours[state]})
    answer = guard.request("Yours", float(want))
    icon = {"approved": "✅", "trimmed": "✂️", "held": "✋"}[answer.status.value]
    st.subheader(f"{icon} {answer.status.value.title()}: daily budget is now ${answer.budget:,.0f}")
    st.write(answer.reason)

with results:
    st.markdown("Average of 60 simulated accounts that were **not** used to tune the thresholds. One campaign of four breaks for a week.")
    df = pd.read_csv(ROOT / "data" / "results.csv").query("days == 7 and incident != 'none'")
    fig = go.Figure()
    for name in SETUPS:
        one = df[df["setup"] == name].set_index("incident").loc[["double", "loss", "page"]]
        fig.add_bar(x=[INCIDENTS[i] for i in one.index], y=one["incident_cost"], name=name, marker_color=COLOR[name],
                    error_y={"array": 1.96 * one["cost_se"], "color": "#666666", "thickness": 1, "width": 3},
                    hovertemplate="$%{y:,.0f}")
    fig.update_layout(title="Profit lost to the incident ($, with 95% range)", barmode="group", bargap=0.35, bargroupgap=0.06, height=400,
                      plot_bgcolor="#ffffff", font_color="#191919", legend={"orientation": "h", "y": -0.15},
                      margin={"l": 10, "r": 10, "t": 50, "b": 10})
    fig.update_yaxes(gridcolor="#e7e7e7", zerolinecolor="#c2c2c2")
    st.plotly_chart(fig, width="stretch")
    st.markdown("- **Counted twice** is the expensive one, because bad data that looks *good* gets rewarded with more budget.\n"
                "- **Budget caps alone** stop most of that loss. The breaker adds the most when tracking goes missing.\n"
                "- **Broken landing page:** the breaker makes no clear difference. The bidder already cuts spend by itself, "
                "so the launch plan ships that part as alerts only.")
    show = df[["incident", "setup", "incident_cost", "caught", "hours_to_catch"]].assign(incident=df["incident"].map(INCIDENTS))
    st.dataframe(show, hide_index=True, width="stretch")
