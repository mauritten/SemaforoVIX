"""
app.py
Aplicacion visual interactiva del Semaforo VIX en Streamlit + Plotly (con curva SPX sincronizada).
"""

from datetime import date, timedelta
from pathlib import Path
import sys

import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.charts import METRIC_CONFIG, build_semaforo_chart, build_vix_levels_chart
from src.market_calendar import get_date_query_banner, get_us_market_status
from src.metrics import build_semaforo_dataset, get_session_window
from src.storage import DEFAULT_DB_PATH, SemaforoStorage
from src.sync import SyncResult, sync_market_data

APP_VERSION = "v1.1 Mauro C"

st.set_page_config(
    page_title="Semáforo VIX",
    page_icon="🚦",
    layout="wide",
    initial_sidebar_state="expanded",
)


def inject_dark_high_contrast_css() -> None:
    """Garantiza contraste nitido en modo oscuro para textos, tarjetas, sidebar y controles."""
    st.markdown(
        """
        <style>
        .stApp {
            background-color: #0b0f17;
            color: #f8fafc;
        }
        [data-testid="stHeader"] {
            background-color: rgba(11, 15, 23, 0.85);
        }
        [data-testid="stSidebar"] {
            background-color: #111827;
            border-right: 1px solid #1f2937;
        }
        [data-testid="stSidebar"] * {
            color: #f8fafc;
        }
        label, .stMarkdown, .stMarkdown p, .stMarkdown li, h1, h2, h3, h4 {
            color: #f8fafc !important;
        }
        input, textarea, [data-baseweb="select"] > div, [data-baseweb="input"] > div {
            background-color: #1e293b !important;
            color: #ffffff !important;
            border-color: #334155 !important;
        }
        [data-baseweb="select"] span, [data-baseweb="select"] div {
            color: #ffffff !important;
        }
        .stButton > button, .stDownloadButton > button {
            background-color: #1e293b;
            color: #f8fafc !important;
            border: 1px solid #475569;
            font-weight: 600;
            border-radius: 8px;
            white-space: nowrap;
        }
        .stButton > button:hover, .stDownloadButton > button:hover {
            background-color: #334155;
            border-color: #38bdf8;
            color: #ffffff !important;
        }
        [data-testid="stMetric"] {
            background-color: #111827;
            border: 1px solid #1f2937;
            border-radius: 10px;
            padding: 14px 16px;
        }
        [data-testid="stMetricLabel"] * {
            color: #cbd5e1 !important;
            font-size: 0.88rem !important;
        }
        [data-testid="stMetricValue"] * {
            color: #ffffff !important;
            font-weight: 700 !important;
        }
        .intraday-banner {
            background: linear-gradient(90deg, rgba(245, 158, 11, 0.22), rgba(217, 119, 6, 0.14));
            border: 1.5px solid #f59e0b;
            border-radius: 10px;
            padding: 14px 18px;
            margin-bottom: 16px;
            color: #fef3c7 !important;
            font-size: 0.98rem;
            line-height: 1.45;
        }
        .signal-banner-verde {
            background: linear-gradient(90deg, rgba(34, 197, 94, 0.24), rgba(16, 185, 129, 0.10));
            border: 2px solid #22c55e;
            border-radius: 12px;
            padding: 18px 22px;
            margin-bottom: 18px;
        }
        .signal-banner-rojo {
            background: linear-gradient(90deg, rgba(239, 68, 68, 0.24), rgba(220, 38, 38, 0.10));
            border: 2px solid #ef4444;
            border-radius: 12px;
            padding: 18px 22px;
            margin-bottom: 18px;
        }
        .signal-banner-insuf {
            background: rgba(148, 163, 184, 0.16);
            border: 2px solid #94a3b8;
            border-radius: 12px;
            padding: 18px 22px;
            margin-bottom: 18px;
        }
        .signal-title {
            font-size: 1.55rem;
            font-weight: 800;
            color: #ffffff;
            margin: 0 0 4px 0;
        }
        .signal-sub {
            font-size: 0.98rem;
            color: #e2e8f0;
            margin: 0;
        }
        [data-testid="stDialog"] div[role="dialog"] {
            background-color: #111827 !important;
            color: #f8fafc !important;
            border: 1px solid #334155;
        }
        .footer-note {
            text-align: center;
            color: #94a3b8 !important;
            font-size: 0.85rem;
            margin-top: 28px;
            padding-top: 12px;
            border-top: 1px solid #1f2937;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.dialog("Cómo leer y calcular el Semáforo VIX")
def show_help_dialog() -> None:
    st.markdown(
        """
        ### ¿Qué mide el Semáforo VIX?
        Compara el **Rolling Yield a 30 días** de la estructura temporal de futuros del VIX frente a su propia **mediana móvil del último año bursátil (252 sesiones)**, acompañado de la curva del **S&P 500 (SPX)** sincronizada en el mismo eje temporal.

        ---

        ### Fórmulas exactas
        1. **VIX 30D Sintético ($F_{30D}$):** Interpolación lineal entre los dos vencimientos mensuales CBOE de futuros VIX que rodean los 30 días calendario ($T_1 \\le 30 \\le T_2$).
        2. **Rolling Yield 30D (%):**
           $$\\text{Rolling Yield}_{30D} = \\left(\\frac{F_{30D}}{\\text{VIX Spot}} - 1\\right) \\times 100$$
           * **Positivo (> 0%):** curva en *contango* (futuro 30D por encima del Spot).
           * **Negativo (< 0%):** curva invertida o *backwardation* (tensión de corto plazo).
        3. **Rolling Yield Anualizado (%):** $\\text{RY}_{30D} \\times \\frac{365}{30}$.
        4. **Mediana Móvil 1Y:** Mediana de las últimas 252 sesiones bursátiles calculada de forma **estrictamente causal** (sin usar datos futuros).

        ---

        ### Regla del Semáforo y Zoom Sincronizado
        * **🟢 VERDE:** Rolling Yield 30D **$\\ge$ Mediana 1Y** (estructura de volatilidad normal o en contango saludable).
        * **🔴 ROJO:** Rolling Yield 30D **< Mediana 1Y** (yield comprimido o curva invertida; alerta de volatilidad).
        * **Zoom sincronizado con SPX:** Al seleccionar un tramo en el gráfico del Semáforo VIX (o en el del SPX), ambos paneles hacen zoom exactamente sobre las mismas fechas. Haz doble clic sobre el gráfico para restablecer la vista.

        ---

        ### Horario de mercado americano
        El cierre oficial del VIX Spot (CBOE) se consolida tras las **16:15 ET** (margen operativo **16:30 ET**, hora de Nueva York).
        Si consultas la app o el día de hoy antes de ese cierre, verás un **cartel de aviso** indicando que el valor del día todavía no cerró y se mostrará el último cierre oficial confirmado.
        """
    )


def run_sync_with_ui(store: SemaforoStorage, force_refresh: bool = False) -> SyncResult:
    """Ejecuta sincronizacion automatica o manual mostrando barra de progreso si descarga huecos."""
    progress_placeholder = st.empty()
    status_placeholder = st.empty()
    progress_bar = None

    def _on_progress(done: int, total: int, current_date: str) -> None:
        nonlocal progress_bar
        if progress_bar is None:
            progress_bar = progress_placeholder.progress(0.0)
        frac = min(1.0, max(0.0, done / max(1, total)))
        progress_bar.progress(frac)
        status_placeholder.caption(
            f"Sincronizando futuros VIX: {done}/{total} sesiones ({frac * 100:.0f}%) · última: {current_date}"
        )

    try:
        result = sync_market_data(
            storage=store,
            force_refresh=force_refresh,
            progress_callback=_on_progress,
        )
    finally:
        progress_placeholder.empty()
        status_placeholder.empty()

    return result


def resolve_effective_date(
    requested_date: date,
    available_dates: list[str],
) -> tuple[str | None, bool]:
    req_iso = requested_date.isoformat()
    if req_iso in available_dates:
        return req_iso, True

    prior = [d for d in available_dates if d <= req_iso]
    if prior:
        return prior[-1], False
    return available_dates[0] if available_dates else None, False


def main() -> None:
    inject_dark_high_contrast_css()

    # Encabezado superior con boton de ayuda "?" a la izquierda
    col_help, col_title = st.columns([0.07, 0.93], vertical_alignment="center")
    with col_help:
        if st.button("?", help="Cómo leer el Semáforo VIX y fórmulas de cálculo", use_container_width=True):
            show_help_dialog()
    with col_title:
        st.title("🚦 Semáforo VIX")

    store = SemaforoStorage(DEFAULT_DB_PATH)
    market_status = get_us_market_status()

    # Sincronizacion automatica en el primer arranque de la sesion
    if "last_sync_result" not in st.session_state:
        with st.spinner("Comprobando actualización automática (VIX Spot, Futuros VIX y S&P 500)..."):
            try:
                st.session_state["last_sync_result"] = run_sync_with_ui(store, force_refresh=False)
                st.session_state["sync_error"] = None
            except Exception as exc:
                st.session_state["last_sync_result"] = None
                st.session_state["sync_error"] = str(exc)

    # Sidebar de controles
    with st.sidebar:
        st.header("Panel de control")

        if st.button("🔄 Actualizar datos ahora", use_container_width=True):
            with st.spinner("Forzando actualización desde CBOE, volchart.io y SPX..."):
                try:
                    st.session_state["last_sync_result"] = run_sync_with_ui(store, force_refresh=True)
                    st.session_state["sync_error"] = None
                    st.rerun()
                except Exception as exc:
                    st.session_state["sync_error"] = str(exc)

        if st.session_state.get("sync_error"):
            st.error(f"Error de red al sincronizar (usando caché local): {st.session_state['sync_error']}")

        sync_res: SyncResult | None = st.session_state.get("last_sync_result")
        if sync_res is not None and sync_res.spx_error:
            st.warning(f"Aviso SPX (usando caché previa si existe): {sync_res.spx_error}")

        st.markdown("---")

    # Cargar datos desde SQLite y construir metricas causales (Fase 4 + SPX)
    df_spot = store.get_spot_df()
    df_fut = store.get_futures_df()
    df_spx = store.get_spx_df()
    df_sem, align_report = build_semaforo_dataset(df_spot, df_fut, df_spx=df_spx)

    if df_sem.empty:
        st.error(
            "No hay datos locales disponibles todavía. Verifica tu conexión a internet y pulsa "
            "'Actualizar datos ahora' en la barra lateral."
        )
        return

    available_dates = df_sem["trade_date"].tolist()
    min_avail_date = date.fromisoformat(available_dates[0])
    max_avail_date = date.fromisoformat(available_dates[-1])
    max_picker_date = max(max_avail_date, market_status.today_et)

    if "picked_date" not in st.session_state:
        st.session_state["picked_date"] = max_avail_date

    # Controles de fecha, metodologia y ventanas en sidebar
    with st.sidebar:
        st.subheader("Fecha de consulta")
        picked_date = st.date_input(
            "Selecciona una fecha",
            value=st.session_state["picked_date"],
            min_value=min_avail_date,
            max_value=max_picker_date,
            help="Si eliges el día de hoy antes del cierre de EE. UU., se mostrará el cartel informativo.",
        )
        st.session_state["picked_date"] = picked_date

        c_q1, c_q2 = st.columns(2)
        with c_q1:
            if st.button("Último cierre", use_container_width=True):
                st.session_state["picked_date"] = max_avail_date
                st.rerun()
        with c_q2:
            if st.button("Hoy (EE. UU.)", use_container_width=True):
                st.session_state["picked_date"] = market_status.today_et
                st.rerun()

        c_q3, c_q4 = st.columns(2)
        with c_q3:
            if st.button("Hace 1 mes", use_container_width=True):
                st.session_state["picked_date"] = max(min_avail_date, max_avail_date - timedelta(days=30))
                st.rerun()
        with c_q4:
            if st.button("Hace 3 meses", use_container_width=True):
                st.session_state["picked_date"] = max(min_avail_date, max_avail_date - timedelta(days=90))
                st.rerun()

        st.markdown("---")
        st.subheader("Configuración visual")

        metric_options = list(METRIC_CONFIG.keys())
        metric_key = st.selectbox(
            "Métrica del gráfico principal",
            options=metric_options,
            format_func=lambda k: METRIC_CONFIG[k]["label"],
            index=0,
        )

        show_spx = st.checkbox(
            "Mostrar S&P 500 (SPX) con zoom sincronizado",
            value=True,
        )

        window_choice = st.selectbox(
            "Ventana visible en gráficos",
            options=["60 sesiones", "126 sesiones", "252 sesiones", "Todo el histórico"],
            index=2,
        )
        table_prev_n = st.slider(
            "Sesiones previas en tabla auditable",
            min_value=5,
            max_value=30,
            value=10,
            step=1,
        )

        st.markdown("---")
        st.subheader("Estado de datos locales")
        summary = store.get_summary()
        st.caption(f"Hora Nueva York: **{market_status.now_et.strftime('%Y-%m-%d %H:%M %Z')}**")
        st.caption(f"Mercado EE. UU.: **{market_status.status_label}**")
        st.caption(f"Último cierre VIX: **{max_avail_date.isoformat()}** ({align_report.aligned_rows} sesiones)")
        if summary["spx_max_date"]:
            st.caption(f"Último cierre SPX: **{summary['spx_max_date']}** ({summary['spx_count']} sesiones)")
        if summary["last_sync_utc"]:
            st.caption(f"Última sincronización (UTC): **{summary['last_sync_utc']}**")

    # 1. Cartel de mercado abierto / dia sin cerrar (prioritario)
    date_banner = get_date_query_banner(picked_date, market_status)
    active_banner = date_banner or market_status.intraday_banner
    if active_banner:
        st.markdown(
            f'<div class="intraday-banner">⏳ <b>Mercado americano en curso / día sin cierre oficial:</b><br>{active_banner}</div>',
            unsafe_allow_html=True,
        )

    effective_date, is_exact = resolve_effective_date(picked_date, available_dates)
    if effective_date is None:
        st.error("No se encontró ninguna sesión alineada para mostrar.")
        return

    if not is_exact and date_banner is None:
        st.info(
            f"La fecha **{picked_date.isoformat()}** no tuvo sesión bursátil oficial "
            f"(fin de semana o festivo EE. UU.). Se muestra el cierre oficial inmediatamente anterior: **{effective_date}**."
        )

    for warn in align_report.warnings:
        st.warning(warn)

    # Fila seleccionada
    row_sel = df_sem[df_sem["trade_date"] == effective_date].iloc[0]
    estado = str(row_sel["semaforo"])
    ry_val = float(row_sel["rolling_yield_pct"])
    med_val = float(row_sel["yield_median_1y"]) if pd.notna(row_sel["yield_median_1y"]) else None

    # 2. Indicador grande del estado del Semaforo
    if estado == "VERDE":
        banner_cls = "signal-banner-verde"
        titulo_sig = f"🟢 SEMÁFORO VERDE · Cierre oficial {effective_date}"
        sub_sig = (
            f"Rolling Yield 30D ({ry_val:+.2f}%) por encima o igual a la mediana móvil 1Y ({med_val:+.2f}%). "
            f"Estructura de futuros en contango favorable."
        )
    elif estado == "ROJO":
        banner_cls = "signal-banner-rojo"
        titulo_sig = f"🔴 SEMÁFORO ROJO · Cierre oficial {effective_date}"
        sub_sig = (
            f"Rolling Yield 30D ({ry_val:+.2f}%) por debajo de la mediana móvil 1Y ({med_val:+.2f}%). "
            f"Yield comprimido o curva invertida (alerta de volatilidad)."
        )
    else:
        banner_cls = "signal-banner-insuf"
        titulo_sig = f"⚪ DATOS INSUFICIENTES · Cierre oficial {effective_date}"
        sub_sig = "Se necesitan al menos 30 sesiones previas para calcular la mediana móvil de referencia."

    st.markdown(
        f'<div class="{banner_cls}"><p class="signal-title">{titulo_sig}</p>'
        f'<p class="signal-sub">{sub_sig}</p></div>',
        unsafe_allow_html=True,
    )

    # 3. Tarjetas metricas clave (incluyendo SPX)
    k1, k2, k3, k4, k5, k6, k7 = st.columns(7)
    k1.metric("VIX Spot", f"{row_sel['vix_spot']:.2f}")
    k2.metric("VIX 30D Sint.", f"{row_sel['vix_30d_synthetic']:.2f}", f"{row_sel['spread_pts']:+.2f} pts")
    k3.metric("Rolling Yield", f"{ry_val:+.2f}%")
    k4.metric(
        "Mediana 1Y",
        f"{med_val:+.2f}%" if med_val is not None else "N/D",
        f"{row_sel['yield_vs_median_pct']:+.2f}%" if pd.notna(row_sel["yield_vs_median_pct"]) else None,
    )
    k5.metric("RY Anual", f"{row_sel['rolling_yield_ann_pct']:+.2f}%")
    k6.metric(
        "Percentil 1Y",
        f"{row_sel['yield_pct_rank_1y']:.1f}%" if pd.notna(row_sel["yield_pct_rank_1y"]) else "N/D",
    )
    spx_val_str = f"{row_sel['spx_close']:,.2f}" if pd.notna(row_sel["spx_close"]) else "N/D"
    spx_ret_str = f"{row_sel['spx_ret_1d_pct']:+.2f}% 1D" if pd.notna(row_sel["spx_ret_1d_pct"]) else None
    k7.metric("S&P 500 (SPX)", spx_val_str, spx_ret_str)

    # 4. Recortar ventana visible hasta la fecha efectiva
    df_up_to_sel = df_sem[df_sem["trade_date"] <= effective_date].copy()
    window_map = {
        "60 sesiones": 60,
        "126 sesiones": 126,
        "252 sesiones": 252,
        "Todo el histórico": len(df_up_to_sel),
    }
    n_plot = window_map[window_choice]
    df_plot = df_up_to_sel.tail(n_plot).copy()

    # 5. Grafico principal (Semaforo VIX + SPX sincronizado en zoom)
    fig_main = build_semaforo_chart(
        df_plot=df_plot,
        selected_date=effective_date,
        metric_key=metric_key,
        recent_tail_n=table_prev_n,
        show_spx=show_spx,
    )
    st.plotly_chart(fig_main, use_container_width=True)

    with st.expander("Ver gráfico de niveles: VIX Spot vs. VIX 30D Sintético", expanded=False):
        fig_levels = build_vix_levels_chart(df_plot=df_plot, selected_date=effective_date)
        st.plotly_chart(fig_levels, use_container_width=True)

    # 6. Tabla auditable de las ultimas sesiones + descargas CSV / HTML
    st.subheader(f"Tabla auditable: últimas {table_prev_n + 1} sesiones hasta {effective_date}")
    df_win, _ = get_session_window(df_sem, target_date=effective_date, n_previous=table_prev_n)

    tabla = df_win[
        [
            "trade_date",
            "spx_close",
            "vix_spot",
            "vix_30d_synthetic",
            "spread_pts",
            "rolling_yield_pct",
            "rolling_yield_ann_pct",
            "yield_median_1y",
            "yield_pct_rank_1y",
            "semaforo",
        ]
    ].copy()
    tabla["semaforo"] = tabla["semaforo"].map(
        {"VERDE": "🟢 VERDE", "ROJO": "🔴 ROJO", "INSUFICIENTE": "⚪ INSUFICIENTE"}
    )
    tabla.columns = [
        "Fecha",
        "SPX",
        "VIX Spot",
        "VIX 30D",
        "Spread (pts)",
        "Rolling Yield (%)",
        "RY Anual (%)",
        "Mediana 1Y (%)",
        "Percentil 1Y (%)",
        "Semáforo",
    ]
    for col in ["SPX", "VIX Spot", "VIX 30D", "Spread (pts)", "Rolling Yield (%)", "RY Anual (%)", "Mediana 1Y (%)"]:
        tabla[col] = tabla[col].round(2)
    tabla["Percentil 1Y (%)"] = tabla["Percentil 1Y (%)"].round(1)

    st.dataframe(tabla.iloc[::-1], use_container_width=True, hide_index=True)

    exp_c1, exp_c2 = st.columns(2)
    with exp_c1:
        csv_bytes = df_sem.to_csv(index=False).encode("utf-8")
        st.download_button(
            label="📥 Descargar histórico completo (CSV)",
            data=csv_bytes,
            file_name=f"semaforo_vix_{effective_date}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    with exp_c2:
        html_bytes = fig_main.to_html(include_plotlyjs="cdn").encode("utf-8")
        st.download_button(
            label="🌐 Exportar gráfico interactivo (HTML)",
            data=html_bytes,
            file_name=f"semaforo_vix_spx_{effective_date}.html",
            mime="text/html",
            use_container_width=True,
        )

    st.markdown(
        f'<div class="footer-note">Semáforo VIX · {APP_VERSION} · Datos públicos oficiales: '
        f'CBOE (VIX Spot), volchart.io (Futuros VIX) y S&P 500 (SPX)</div> hecho x Mauro C.',
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()