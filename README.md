# 🚦 Semáforo VIX, cuando no operar en los mercados
link directo: https://semaforovix.streamlit.app/

Aplicación interactiva y autoactualizable en Python (**SQLite + Plotly + Streamlit**) que calcula diariamente el **Rolling Yield a 30 días** de la estructura temporal de futuros del VIX, lo compara contra su **mediana móvil causal de 1 año (252 sesiones)** y lo muestra junto a la curva del **S&P 500 (SPX)** con zoom y cursor sincronizados.

Ayuda a principiantes a entender cuando quedarse solo como espectadores y no operar en situacion de backwardation, sobretodo si solamente operan long.

No requiere claves de API ni suscripciones de pago: al ejecutarse detecta automáticamente qué cierres faltan hasta la fecha actual y actualiza su caché local en segundos.

---

## Características principales

* **Actualización automática por fecha:** En el primer arranque descarga ~1 año bursátil completo; en ejecuciones posteriores solo descarga las sesiones nuevas faltantes.
* **Control de horario del mercado americano (`America/New_York`):** Excluye velas intradía incompletas antes del cierre oficial (16:15 ET / consolidación 16:30 ET) y muestra un **cartel informativo** avisando que el valor del día todavía no cerró.
* **Cálculo 100% causal (sin *look-ahead bias*):** La mediana móvil y el percentil anual en cada sesión usan únicamente datos hasta ese cierre inclusive.
* **Panel SPX sincronizado:** Al hacer zoom o pasar el cursor sobre el Semáforo VIX, el S&P 500 se sincroniza en fechas, línea vertical y cuadro emergente.
* **Auditoría y exportación:** Tabla de últimas sesiones, selector histórico de fechas, exportación de histórico en **CSV** y gráfico interactivo en **HTML**.

---

## Metodología

1. **VIX 30D Sintético ($F_{30D}$):** Interpolación lineal entre los dos futuros mensuales CBOE del VIX cuyos días a vencimiento rodean los 30 días calendario ($T_1 \le 30 \le T_2$).
2. **Rolling Yield 30D (%):**
   $$\text{RY}_{30D} = \left(\frac{F_{30D}}{\text{VIX Spot}} - 1\right) \times 100$$
3. **Rolling Yield Anualizado (%):** $\text{RY}_{30D} \times \frac{365}{30}$.
4. **Regla del Semáforo:**
   * **🟢 VERDE:** $\text{RY}_{30D} \ge \text{Mediana Móvil 252 sesiones}$
   * **🔴 ROJO:** $\text{RY}_{30D} < \text{Mediana Móvil 252 sesiones}$

**Fuentes de datos públicas:**
* VIX Spot: CSV histórico oficial diario de **CBOE**.
* Curva de futuros VIX: **volchart.io**.
* S&P 500 (SPX): **Yahoo Finance** (`^GSPC`) con respaldo automático en **Stooq**.

---

## Instalación y uso rápido

### Opción A — Windows (doble clic)
1. Descarga o clona el repositorio:
   ```bash
   git clone [https://github.com/TU_USUARIO/SemaforoVIX.git](https://github.com/TU_USUARIO/SemaforoVIX.git)
   cd SemaforoVIX
