import os
import re
import glob
import tempfile
import unicodedata

import gdown
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Consumo Energético UNLP",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ============================================================
# CONFIGURACIÓN: carpeta pública de Google Drive con los CSV
# ============================================================
CARPETA_DRIVE_URL = (
    "https://drive.google.com/drive/folders/1pRSys-LCNFFrGpyqubwFNO74LFZcySph"
)

ANIOS_OBJETIVO = [2019, 2025]

PATRONES = {
    "consumo_electricidad":    lambda n: "consumo" in n and "elec" in n,
    "intermedia_electricidad": lambda n: "interm" in n and "elec" in n,
    "consumo_gas":             lambda n: "consumo" in n and "gas" in n,
    "intermedia_gas":          lambda n: "interm" in n and "gas" in n,
    "dependencias":            lambda n: "dependencias" in n,
    "construcciones":          lambda n: "03.construcciones" in n or (
        "construcciones" in n and "historial" not in n
    ),
}

NOMBRES_FACULTADES = {
    3001: "Facultad de Arquitectura y Urbanismo",
    3002: "Facultad de Bellas Artes",
    3003: "Facultad de Ciencias Agrarias y Forestales",
    3004: "Facultad de Ciencias Astronómicas y Geofísicas",
    3005: "Facultad de Ciencias Económicas",
    3006: "Facultad de Ciencias Exactas",
    3007: "Facultad de Ciencias Jurídicas y Sociales",
    3008: "Facultad de Ciencias Médicas",
    3009: "Facultad de Ciencias Naturales y Museo",
    3010: "Facultad de Ciencias Veterinarias",
    3011: "Facultad de Humanidades y Ciencias de la Educación",
    3012: "Facultad de Informática",
    3013: "Facultad de Ingeniería",
    3014: "Facultad de Odontología",
    3015: "Facultad de Periodismo y Comunicación Social",
    3016: "Facultad de Psicología",
    3017: "Facultad de Trabajo Social",
}

SUPERFICIES_CUBIERTAS = {
    3001: 9154.0,
    3002: 19742.0,
    3003: 39365.0,
    3004: 15500.0,
    3005: 5190.0,
    3006: 43397.0,
    3007: 11500.0,
    3008: 25000.0,
    3009: 33684.0,
    3010: 39767.0,
    3011: 19547.0,
    3012: 8783.0,
    3013: 39466.0,
    3014: 6500.0,
    3015: 8571.0,
    3016: 7200.0,
    3017: 4404.0,
}


# ============================================================
# UTILIDADES DE LECTURA Y NORMALIZACIÓN
# ============================================================

def _quitar_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _leer_csv_con_fallback(path: str) -> pd.DataFrame:
    """Lee CSVs exportados desde Excel en español (prioriza ';' y encodings Windows/UTF-8)."""
    intentos = [
        {"sep": ";", "encoding": "utf-8-sig"},
        {"sep": ";", "encoding": "cp1252"},
        {"sep": ";", "encoding": "latin-1"},
        {"sep": ",", "encoding": "utf-8-sig"},
        {"sep": ",", "encoding": "cp1252"},
    ]
    for kwargs in intentos:
        try:
            df = pd.read_csv(path, **kwargs)
            if df.shape[1] > 1:
                return df
        except UnicodeDecodeError:
            continue
        except Exception:
            continue
    return pd.read_csv(path, sep=None, engine="python", encoding="latin-1")


def _normalizar_columnas(df: pd.DataFrame) -> pd.DataFrame:
    cols_limpias = []
    for col in df.columns:
        c = _quitar_acentos(str(col).strip().lower())
        c = re.sub(r"[^a-z0-9]+", "_", c).strip("_")
        # Corrige casos donde 'Año' perdió la 'ñ' antes de normalizar (ej. 'a_o' -> 'ano')
        if c in ("a_o", "ao", "anio"):
            c = "ano"
        cols_limpias.append(c)
    df.columns = cols_limpias
    return df


def _clasificar_archivo(nombre: str) -> str | None:
    n = _quitar_acentos(nombre.lower())
    orden = (
        "intermedia_electricidad",
        "intermedia_gas",
        "consumo_electricidad",
        "consumo_gas",
        "dependencias",
        "construcciones",
    )
    for clave in orden:
        if PATRONES[clave](n):
            return clave
    return None


@st.cache_data(ttl=3600, show_spinner="Descargando CSV desde Google Drive...")
def cargar_csvs_desde_drive() -> dict[str, pd.DataFrame | None]:
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            gdown.download_folder(
                url=CARPETA_DRIVE_URL,
                output=tmpdir,
                quiet=True,
                use_cookies=False,
                remaining_ok=True,
            )
        except Exception as exc:
            raise RuntimeError(
                f"Fallo en gdown.download_folder: {exc}. "
                "Asegurate de tener gdown>=5.1.0 en requirements.txt."
            )

        rutas = glob.glob(os.path.join(tmpdir, "**", "*.csv"), recursive=True)
        rutas += glob.glob(os.path.join(tmpdir, "**", "*.CSV"), recursive=True)
        rutas = sorted(set(rutas))

        if not rutas:
            raise RuntimeError(
                "No se descargó ningún CSV desde la carpeta de Drive. "
                f"Contenido temporal: {os.listdir(tmpdir) or 'vacío'}. "
                "Verificá que la carpeta sea pública ('Cualquier persona con el enlace')."
            )

        csvs = {}
        for ruta in rutas:
            nombre = os.path.basename(ruta)
            try:
                df = _normalizar_columnas(_leer_csv_con_fallback(ruta))
                csvs[nombre] = df
            except Exception:
                csvs[nombre] = None

        return csvs


# ============================================================
# LIMPIEZA Y CRUCE DE DATOS
# ============================================================

def a_numero(serie: pd.Series, default: float | None = None) -> pd.Series:
    """Convierte strings numéricos con coma decimal o '%' a float."""
    s = (
        serie.astype(str)
        .str.replace("%", "", regex=False)
        .str.replace(",", ".", regex=False)
        .str.strip()
    )
    num = pd.to_numeric(s, errors="coerce")
    return num.fillna(default) if default is not None else num


def limpiar_cobertura(serie: pd.Series) -> pd.Series:
    valores = a_numero(serie, default=100.0)
    # Si viene como 50 o 100 (porcentaje), lo pasa a 0.50 o 1.00; si ya viene como 0.5, lo deja igual
    return valores.where(valores <= 1.0, valores / 100.0)


def preparar_datos(
    df_consumo: pd.DataFrame,
    df_intermedia: pd.DataFrame,
    col_consumo: str,
    col_medidor: str,
) -> pd.DataFrame:
    df_c = df_consumo.copy()
    df_i = df_intermedia.copy()

    df_c[col_medidor] = a_numero(df_c[col_medidor])
    df_i[col_medidor] = a_numero(df_i[col_medidor])
    df_i["id_dependencias"] = a_numero(df_i["id_dependencias"])

    # Agrupamos cobertura por medidor y dependencia para evitar duplicar consumos si hay varias sedes
    agg_cols = {"porcentaje_cobertura": lambda s: limpiar_cobertura(s).sum()} if "porcentaje_cobertura" in df_i.columns else {}
    if agg_cols:
        df_i["factor"] = limpiar_cobertura(df_i["porcentaje_cobertura"])
        df_i_grp = (
            df_i.dropna(subset=[col_medidor, "id_dependencias"])
            .groupby([col_medidor, "id_dependencias"], as_index=False)["factor"]
            .sum()
        )
    else:
        df_i_grp = (
            df_i.dropna(subset=[col_medidor, "id_dependencias"])[[col_medidor, "id_dependencias"]]
            .drop_duplicates()
        )
        df_i_grp["factor"] = 1.0

    df = df_c.merge(df_i_grp, on=col_medidor, how="inner")
    df["id_dependencias"] = df["id_dependencias"].astype(int)
    df = df[df["id_dependencias"].between(3001, 3017)].copy()

    if "ano" in df.columns:
        df["ano"] = a_numero(df["ano"])
        df = df.dropna(subset=["ano"])
        df["ano"] = df["ano"].astype(int)

    if "mes" in df.columns:
        df["mes"] = a_numero(df["mes"], default=0).astype(int)

    df[col_consumo] = a_numero(df[col_consumo], default=0.0)
    df["consumo_ajustado"] = df[col_consumo] * df["factor"]
    df["facultad"] = df["id_dependencias"].map(NOMBRES_FACULTADES)
    return df


# ============================================================
# INTERFAZ PRINCIPAL
# ============================================================

st.title("⚡ Gestión y Análisis de Consumo Energético — UNLP")
st.markdown("*Dashboard conectado a la carpeta de Google Drive y desplegado en Streamlit.*")

try:
    csvs = cargar_csvs_desde_drive()
except Exception as e:
    st.error(f"❌ Error al descargar la carpeta de Google Drive:\n\n`{e}`")
    st.stop()

with st.expander("🔍 Diagnóstico: archivos detectados en la carpeta de Drive", expanded=False):
    for nombre, df in csvs.items():
        if df is None:
            st.warning(f"❌ `{nombre}` — no se pudo leer")
        else:
            clasif = _clasificar_archivo(nombre) or "sin clasificar"
            st.success(
                f"✅ `{nombre}` → **{clasif}** — "
                f"{df.shape[0]} filas × {df.shape[1]} columnas | cols: `{list(df.columns)}`"
            )

mapeo: dict[str, pd.DataFrame] = {}
for nombre, df in csvs.items():
    if df is None:
        continue
    clasif = _clasificar_archivo(nombre)
    if clasif and clasif not in mapeo:
        mapeo[clasif] = df

requeridos = [
    "consumo_electricidad",
    "intermedia_electricidad",
    "consumo_gas",
    "intermedia_gas",
]
faltantes = [k for k in requeridos if k not in mapeo]
if faltantes:
    st.error(
        "No se encontraron los siguientes archivos necesarios: "
        + ", ".join(f"`{k}`" for k in faltantes)
    )
    st.stop()

df_elec_raw = mapeo["consumo_electricidad"]
df_int_elec = mapeo["intermedia_electricidad"]
df_gas_raw = mapeo["consumo_gas"]
df_int_gas = mapeo["intermedia_gas"]

# --- Barra lateral ---
st.sidebar.title("Navegación")
opcion = st.sidebar.radio(
    "Selecciona una vista:",
    [
        "Inicio & KPIs",
        "Consumo Eléctrico",
        "Consumo de Gas",
        "Indicadores Eficiencia (m²)",
    ],
)

if opcion == "Inicio & KPIs":
    st.subheader("📍 Estado General del Sistema")
    col1, col2, col3 = st.columns(3)
    col1.metric("Facultades Monitoreadas", "17")
    col2.metric("Fuentes Energéticas", "Electricidad y Gas")
    col3.metric("Período Comparativo", "2019 vs 2025")
    st.info(
        "Usa el menú lateral para explorar el consumo eléctrico, el consumo de gas "
        "y el indicador por m² cubierto."
    )

elif opcion == "Consumo Eléctrico":
    st.subheader("⚡ Consumo Eléctrico Ajustado")
    df_elec = preparar_datos(
        df_elec_raw,
        df_int_elec,
        col_consumo="consumo_electricidad",
        col_medidor="id_medidor_electricidad",
    )

    if df_elec.empty:
        st.warning("No se encontraron registros eléctricos para las facultades 3001–3017.")
        st.stop()

    anios_disponibles = sorted(a for a in df_elec["ano"].unique() if a in ANIOS_OBJETIVO)
    if not anios_disponibles:
        st.warning(f"No hay datos eléctricos para {ANIOS_OBJETIVO}. Años hallados: {sorted(df_elec['ano'].unique())}")
        st.stop()

    anio_sel = st.selectbox("Selecciona un año:", anios_disponibles, index=len(anios_disponibles) - 1)
    df_anio = df_elec[df_elec["ano"] == anio_sel]

    df_agrupado = (
        df_anio.groupby("facultad", as_index=False)["consumo_ajustado"]
        .sum()
        .sort_values(by="consumo_ajustado", ascending=True)
    )

    fig_bar = px.bar(
        df_agrupado,
        x="consumo_ajustado",
        y="facultad",
        orientation="h",
        title=f"Consumo Eléctrico Ajustado por Facultad ({anio_sel})",
        labels={"consumo_ajustado": "Consumo Ajustado (kWh)", "facultad": "Facultad"},
        color_discrete_sequence=["teal"],
    )
    st.plotly_chart(fig_bar, use_container_width=True)

    # Solo graficamos evolución mensual cuando hay desagregación por mes (mes > 0)
    if "mes" in df_anio.columns and (df_anio["mes"] > 0).any():
        df_mensual = (
            df_anio[df_anio["mes"] > 0]
            .groupby(["mes", "facultad"], as_index=False)["consumo_ajustado"]
            .sum()
            .sort_values(by="mes")
        )
        fig_line = px.line(
            df_mensual,
            x="mes",
            y="consumo_ajustado",
            color="facultad",
            markers=True,
            title=f"Evolución Mensual del Consumo Eléctrico ({anio_sel})",
            labels={"consumo_ajustado": "Consumo Ajustado (kWh)", "mes": "Mes"},
        )
        st.plotly_chart(fig_line, use_container_width=True)
    else:
        st.caption(f"ℹ️ Los datos del año {anio_sel} corresponden a totales anuales consolidados (Mes = 0).")

elif opcion == "Consumo de Gas":
    st.subheader("🔥 Consumo de Gas Ajustado (2019 vs 2025)")
    df_gas = preparar_datos(
        df_gas_raw,
        df_int_gas,
        col_consumo="consumo_gas",
        col_medidor="id_medidor_gas",
    )

    if df_gas.empty:
        st.warning("No se encontraron registros de gas para las facultades 3001–3017.")
        st.stop()

    df_comp = (
        df_gas[df_gas["ano"].isin(ANIOS_OBJETIVO)]
        .groupby(["ano", "facultad"], as_index=False)["consumo_ajustado"]
        .sum()
    )

    if df_comp.empty:
        st.warning(f"No hay datos de gas para {ANIOS_OBJETIVO}. Años hallados: {sorted(df_gas['ano'].unique())}")
        st.stop()

    df_comp["ano_label"] = df_comp["ano"].astype(str)

    fig_comp = px.bar(
        df_comp,
        x="consumo_ajustado",
        y="facultad",
        color="ano_label",
        barmode="group",
        title="Comparativa de Consumo de Gas Ajustado: 2019 vs 2025",
        labels={
            "consumo_ajustado": "Consumo Ajustado (m³)",
            "facultad": "Facultad",
            "ano_label": "Año",
        },
        color_discrete_map={"2019": "#A6C0E5", "2025": "#336699"},
    )
    st.plotly_chart(fig_comp, use_container_width=True)

elif opcion == "Indicadores Eficiencia (m²)":
    st.subheader("📊 Consumo Eléctrico Específico por m² Cubierto (2025)")
    df_elec = preparar_datos(
        df_elec_raw,
        df_int_elec,
        col_consumo="consumo_electricidad",
        col_medidor="id_medidor_electricidad",
    )
    df_2025 = df_elec[df_elec["ano"] == 2025]

    if df_2025.empty:
        st.warning("No hay datos eléctricos correspondientes al año 2025.")
        st.stop()

    df_kwh = df_2025.groupby("id_dependencias", as_index=False)["consumo_ajustado"].sum()
    df_kwh["facultad"] = df_kwh["id_dependencias"].map(NOMBRES_FACULTADES)
    df_kwh["superficie_m2"] = df_kwh["id_dependencias"].map(SUPERFICIES_CUBIERTAS)
    df_kwh = df_kwh.dropna(subset=["superficie_m2"])
    df_kwh = df_kwh[df_kwh["superficie_m2"] > 0]
    df_kwh["kwh_m2"] = df_kwh["consumo_ajustado"] / df_kwh["superficie_m2"]
    df_kwh = df_kwh.sort_values(by="kwh_m2", ascending=True)

    media_unlp = df_kwh["kwh_m2"].mean()

    fig_eff = px.bar(
        df_kwh,
        x="kwh_m2",
        y="facultad",
        orientation="h",
        title="Consumo Específico Eléctrico (kWh / m²) — Año 2025",
        labels={"kwh_m2": "kWh / m² cubierto", "facultad": "Facultad"},
        color_discrete_sequence=["dimgray"],
    )
    fig_eff.add_vline(
        x=media_unlp,
        line_dash="dash",
        line_color="red",
        annotation_text=f"Media: {media_unlp:.2f} kWh/m²",
    )
    st.plotly_chart(fig_eff, use_container_width=True)
