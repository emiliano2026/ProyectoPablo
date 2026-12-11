import os
import re
import glob
import unicodedata

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="Consumo Energético UNLP",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

ANIOS_OBJETIVO = [2019, 2025]

PATRONES = {
    "consumo_electricidad":    lambda n: "consumo" in n and "elec" in n,
    "intermedia_electricidad": lambda n: "interm" in n and "elec" in n,
    "consumo_gas":             lambda n: "consumo" in n and "gas" in n,
    "intermedia_gas":          lambda n: "interm" in n and "gas" in n,
    "dependencias":            lambda n: "dependencias" in n,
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


# ============================================================
# FUNCIONES DE LECTURA Y NORMALIZACIÓN
# ============================================================

def _quitar_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _leer_csv_seguro(path: str) -> pd.DataFrame:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        for sep in (";", ","):
            try:
                df = pd.read_csv(path, sep=sep, encoding=enc)
                if df.shape[1] > 1:
                    return df
            except Exception:
                continue
    return pd.read_csv(path, sep=None, engine="python", encoding="latin-1")


def _normalizar_columnas(df: pd.DataFrame) -> pd.DataFrame:
    df = df.loc[:, ~df.columns.astype(str).str.startswith("Unnamed")].copy()
    cols_limpias = []
    for col in df.columns:
        c = _quitar_acentos(str(col).strip().lower())
        c = re.sub(r"[^a-z0-9]+", "_", c).strip("_")
        if c in ("a_o", "ao", "anio"):
            c = "ano"
        cols_limpias.append(c)
    df.columns = cols_limpias
    return df


def _clasificar_archivo(nombre: str) -> str | None:
    n = _quitar_acentos(nombre.lower())
    for clave in (
        "intermedia_electricidad",
        "intermedia_gas",
        "consumo_electricidad",
        "consumo_gas",
        "dependencias",
    ):
        if PATRONES[clave](n):
            return clave
    return None


def a_numero(serie: pd.Series, default: float | None = None) -> pd.Series:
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
    return valores.where(valores <= 1.0, valores / 100.0)


@st.cache_data(show_spinner="Cargando datos...")
def cargar_datos() -> tuple[dict[str, pd.DataFrame], dict[int, str]]:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    rutas = glob.glob(os.path.join(base_dir, "**", "*.csv"), recursive=True)
    rutas += glob.glob(os.path.join(base_dir, "**", "*.CSV"), recursive=True)
    rutas = sorted(set(rutas))

    mapeo: dict[str, pd.DataFrame] = {}
    for ruta in rutas:
        clave = _clasificar_archivo(os.path.basename(ruta))
        if clave and clave not in mapeo:
            df = _normalizar_columnas(_leer_csv_seguro(ruta)).dropna(how="all")
            mapeo[clave] = df

    # Catálogo de nombres de dependencias (usa 00.Dependencias.csv si está, o el diccionario base)
    catalogo_dep = dict(NOMBRES_FACULTADES)
    if "dependencias" in mapeo:
        df_dep = mapeo["dependencias"].copy()
