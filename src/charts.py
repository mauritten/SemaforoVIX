"""
src/charts.py
Modulo grafico desacoplado en Plotly para el Semaforo VIX con panel SPX sincronizado
en un unico eje X (zoom, linea vertical y tooltip unificado compartidos entre ambos paneles).
"""

from typing import Any
import numpy as np
import pandas as pd
import plotly.graph_objects as go

METRIC_CONFIG: dict[str, dict[str, Any]] = {
    "rolling_yield_pct": {
        "label": "Rolling Yield 30D (%)",
        "title": "Semáforo VIX: Rolling Yield 30D (%) vs. Mediana Móvil 1Y",
        "y_label": "Rolling Yield 30D (%)",
        "unit": "%",
        "median_col": "yield_median_1y",
        "median_scale": 1.0,
    },
    "rolling_yield_ann_pct": {
        "label": "Rolling Yield Anualizado (%)",
        "title": "Semáforo VIX: Rolling Yield Anualizado (%) vs. Mediana 1Y Anualizada",
        "y_label": "Rolling Yield Anualizado (%)",
        "unit": "%",
        "median_col": "yield_median_1y",
        "median_scale": 365.0 / 30.0,
    },
    "spread_pts": {
        "label": "Diferencial Absoluto (pts VIX)",
        "title": "Diferencial Absoluto: VIX 30D Sintético − VIX Spot (puntos)",
        "y_label": "Spread Absoluto (pts VIX)",
        "unit": " pts",
        "median_col": None,
        "median_scale": 1.0,
    },
}

REGIME_COLORS = {
    "VERDE": "#22c55e",
    "ROJO": "#ef4444",
    "INSUFICIENTE": "#94a3b8",
}


def build_semaforo_chart(
    df_plot: pd.DataFrame,
    selected_date: str,
    metric_key: str = "rolling_yield_pct",
    recent_tail_n: int = 10,
    show_spx: bool = True,
) -> go.Figure:
    """
    Construye el grafico principal del Semaforo VIX en tema oscuro.
    Cuando show_spx=True y hay cierres de SPX, usa un UNICO eje X compartido ('x') con dos
    dominios verticales ('y' arriba para el Semaforo y 'y2' abajo para el SPX).
    """
    cfg = METRIC_CONFIG[metric_key]
    data = df_plot.reset_index(drop=True).copy()
    unit = cfg["unit"]
    has_spx = bool(show_spx and "spx_close" in data.columns and data["spx_close"].notna().any())

    fig = go.Figure()

    # --- PANEL SUPERIOR (yaxis='y'): SEMAFORO VIX ---
    fig.add_trace(
        go.Scatter(
            x=data["trade_date"],
            y=data[metric_key],
            xaxis="x",
            yaxis="y",
            mode="lines",
            name="Trayectoria histórica",
            line=dict(color="rgba(148, 163, 184, 0.55)", width=1.6),
            hoverinfo="skip",
        )
    )

    label_map = {
        "VERDE": "Sesión VERDE (≥ Mediana 1Y)",
        "ROJO": "Sesión ROJO (< Mediana 1Y)",
        "INSUFICIENTE": "Datos insuficientes (< 30 ses.)",
    }
    for estado in ["VERDE", "ROJO", "INSUFICIENTE"]:
        sub = data[data["semaforo"] == estado]
        if sub.empty:
            continue
        custom = np.stack(
            [
                sub["vix_spot"].to_numpy(),
                sub["vix_30d_synthetic"].to_numpy(),
                sub["rolling_yield_pct"].to_numpy(),
                sub["semaforo"].to_numpy(),
            ],
            axis=-1,
        )
        fig.add_trace(
            go.Scatter(
                x=sub["trade_date"],
                y=sub[metric_key],
                xaxis="x",
                yaxis="y",
                mode="markers",
                name=label_map[estado],
                marker=dict(
                    color=REGIME_COLORS[estado],
                    size=6.5,
                    opacity=0.90,
                    line=dict(color="#0b0f17", width=0.6),
                ),
                customdata=custom,
                hovertemplate=(
                    f"<b>%{{y:+.2f}}{unit}</b> · Spot: %{{customdata[0]:.2f}} · "
                    "30D: %{customdata[1]:.2f} · RY: %{customdata[2]:+.2f}% · "
                    "<b>%{customdata[3]}</b><extra></extra>"
                ),
            )
        )

    if cfg["median_col"] is not None and cfg["median_col"] in data.columns:
        med_series = data[cfg["median_col"]] * cfg["median_scale"]
        fig.add_trace(
            go.Scatter(
                x=data["trade_date"],
                y=med_series,
                xaxis="x",
                yaxis="y",
                mode="lines",
                name="Mediana Móvil 1Y (252 ses.)",
                line=dict(color="#f59e0b", width=2.4, dash="dash"),
                hovertemplate=f"Mediana 1Y: <b>%{{y:+.2f}}{unit}</b><extra></extra>",
            )
        )

    sel_matches = data.index[data["trade_date"] == selected_date]
    sel_pos = int(sel_matches[0]) if not sel_matches.empty else None

    if sel_pos is not None:
        tail_start = max(0, sel_pos - recent_tail_n)
        recent_slice = data.iloc[tail_start : sel_pos + 1]

        fig.add_trace(
            go.Scatter(
                x=recent_slice["trade_date"],
                y=recent_slice[metric_key],
                xaxis="x",
                yaxis="y",
                mode="lines",
                name=f"Trayectoria reciente ({len(recent_slice)} ses.)",
                line=dict(color="#38bdf8", width=2.8),
                hoverinfo="skip",
            )
        )

        sel_row = data.iloc[sel_pos]
        sel_val = float(sel_row[metric_key])
        sel_color = REGIME_COLORS.get(str(sel_row["semaforo"]), "#38bdf8")

        fig.add_trace(
            go.Scatter(
                x=[sel_row["trade_date"]],
                y=[sel_val],
                xaxis="x",
                yaxis="y",
                mode="markers+text",
                name=f"Fecha seleccionada ({selected_date})",
                marker=dict(
                    color=sel_color,
                    size=14,
                    symbol="circle",
                    line=dict(color="#ffffff", width=2.5),
                ),
                text=[f"  {sel_val:+.2f}{unit}"],
                textposition="top right",
                textfont=dict(color="#ffffff", size=12),
                hoverinfo="skip",
            )
        )

    # Linea horizontal de referencia y=0 dentro del panel superior
    fig.add_shape(
        type="line",
        xref="paper",
        x0=0.0,
        x1=1.0,
        yref="y",
        y0=0.0,
        y1=0.0,
        line=dict(width=1.3, dash="dot", color="rgba(226, 232, 240, 0.55)"),
    )
    fig.add_annotation(
        xref="paper",
        x=0.005,
        xanchor="left",
        yref="y",
        y=0.0,
        yanchor="top",
        text="0 (Contango ↑ / Backwardation ↓)",
        showarrow=False,
        font=dict(color="#cbd5e1", size=11),
    )

    # Titulo del panel superior
    fig.add_annotation(
        xref="paper",
        yref="paper",
        x=0.0,
        xanchor="left",
        y=1.02 if has_spx else 1.03,
        yanchor="bottom",
        text=f"<b>{cfg['title']}</b>",
        showarrow=False,
        font=dict(color="#f8fafc", size=15),
    )

    # --- PANEL INFERIOR (yaxis='y2'): S&P 500 (SPX) EN EL MISMO EJE X ---
    if has_spx:
        fig.add_trace(
            go.Scatter(
                x=data["trade_date"],
                y=data["spx_close"],
                xaxis="x",
                yaxis="y2",
                mode="lines",
                name="S&P 500 (SPX)",
                line=dict(color="#a78bfa", width=2.2),
                connectgaps=False,
                hovertemplate="S&P 500 (SPX): <b>%{y:,.2f}</b><extra></extra>",
            )
        )

        if sel_pos is not None and pd.notna(data.iloc[sel_pos]["spx_close"]):
            sel_spx = float(data.iloc[sel_pos]["spx_close"])
            fig.add_trace(
                go.Scatter(
                    x=[selected_date],
                    y=[sel_spx],
                    xaxis="x",
                    yaxis="y2",
                    mode="markers+text",
                    name="SPX cierre seleccionado",
                    showlegend=False,
                    marker=dict(
                        color="#a78bfa",
                        size=11,
                        line=dict(color="#ffffff", width=2),
                    ),
                    text=[f"  {sel_spx:,.2f}"],
                    textposition="top right",
                    textfont=dict(color="#ede9fe", size=11),
                    hoverinfo="skip",
                )
            )

        fig.add_annotation(
            xref="paper",
            yref="paper",
            x=0.0,
            xanchor="left",
            y=0.355,
            yanchor="bottom",
            text="<b>S&P 500 (SPX) · Cierre diario </b>",
            showarrow=False,
            font=dict(color="#f8fafc", size=14),
        )

    # Configuracion de ejes: UNICO xaxis ('x') anclado al panel inferior
    layout_kwargs: dict[str, Any] = dict(
        paper_bgcolor="#0b0f17",
        plot_bgcolor="#111827",
        font=dict(color="#f1f5f9", family="Inter, Segoe UI, sans-serif"),
        hovermode="x unified",
        spikedistance=-1,
        hoverdistance=-1,
        hoverlabel=dict(
            bgcolor="rgba(15, 23, 42, 0.94)",
            bordercolor="#475569",
            font=dict(color="#f8fafc", size=12),
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.07 if has_spx else 1.08,
            xanchor="left",
            x=0.0,
            bgcolor="rgba(11,15,23,0.65)",
            font=dict(color="#f1f5f9", size=11),
        ),
        margin=dict(l=70, r=35, t=115, b=55),
        height=720 if has_spx else 520,
        xaxis=dict(
            title="Fecha de cierre (mercado EE. UU.)",
            domain=[0.0, 1.0],
            anchor="y2" if has_spx else "y",
            showgrid=True,
            gridcolor="rgba(255,255,255,0.06)",
            zeroline=False,
            color="#e2e8f0",
            showspikes=True,
            spikemode="across",
            spikesnap="cursor",
            spikethickness=1.2,
            spikedash="dot",
            spikecolor="rgba(226, 232, 240, 0.70)",
        ),
        yaxis=dict(
            title=cfg["y_label"],
            domain=[0.42, 1.0] if has_spx else [0.0, 1.0],
            anchor="x",
            showgrid=True,
            gridcolor="rgba(255,255,255,0.08)",
            zeroline=False,
            color="#e2e8f0",
        ),
    )

    if has_spx:
        layout_kwargs["yaxis2"] = dict(
            title="S&P 500 (SPX · puntos)",
            domain=[0.0, 0.34],
            anchor="x",
            showgrid=True,
            gridcolor="rgba(255,255,255,0.08)",
            zeroline=False,
            color="#e2e8f0",
        )

    fig.update_layout(**layout_kwargs)
    return fig


def build_vix_levels_chart(df_plot: pd.DataFrame, selected_date: str) -> go.Figure:
    """Grafico secundario: niveles de VIX Spot vs VIX 30D Sintetico."""
    data = df_plot.reset_index(drop=True).copy()
    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=data["trade_date"],
            y=data["vix_spot"],
            mode="lines",
            name="VIX Spot (CBOE cierre oficial)",
            line=dict(color="#f97316", width=2.0),
            hovertemplate="VIX Spot: <b>%{y:.2f}</b><extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=data["trade_date"],
            y=data["vix_30d_synthetic"],
            mode="lines",
            name="VIX 30D Sintético (Futuros interpolados)",
            line=dict(color="#38bdf8", width=2.2),
            hovertemplate="VIX 30D Sintético: <b>%{y:.2f}</b><extra></extra>",
        )
    )

    sel = data[data["trade_date"] == selected_date]
    if not sel.empty:
        row = sel.iloc[0]
        fig.add_trace(
            go.Scatter(
                x=[selected_date, selected_date],
                y=[float(row["vix_spot"]), float(row["vix_30d_synthetic"])],
                mode="markers",
                name=f"Cierre {selected_date}",
                marker=dict(
                    color=["#f97316", "#38bdf8"],
                    size=11,
                    line=dict(color="#ffffff", width=2),
                ),
                hoverinfo="skip",
            )
        )

    fig.update_layout(
        title=dict(
            text="Niveles de Volatilidad: VIX Spot vs. VIX 30D Sintético",
            font=dict(color="#f8fafc", size=16),
            x=0.01,
        ),
        paper_bgcolor="#0b0f17",
        plot_bgcolor="#111827",
        font=dict(color="#f1f5f9", family="Inter, Segoe UI, sans-serif"),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor="rgba(15, 23, 42, 0.94)",
            bordercolor="#475569",
            font=dict(color="#f8fafc", size=12),
        ),
        xaxis=dict(
            title="Fecha de cierre (mercado EE. UU.)",
            showgrid=True,
            gridcolor="rgba(255,255,255,0.06)",
            color="#e2e8f0",
        ),
        yaxis=dict(
            title="Nivel de volatilidad implícita (puntos VIX)",
            showgrid=True,
            gridcolor="rgba(255,255,255,0.08)",
            color="#e2e8f0",
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0.0,
            bgcolor="rgba(11,15,23,0.65)",
            font=dict(color="#f1f5f9", size=11),
        ),
        margin=dict(l=65, r=30, t=85, b=50),
        height=370,
    )
    return fig