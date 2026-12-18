import os
import json
import glob
import requests
import numpy as np
import pandas as pd

RAW_DIR = "data/raw"
OUT_DIR = "data/processed"
ARCHIVO_SALIDA = "licitaciones_limpias"
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "gemma4:26b"


def _to_bool(series):
    s = series.astype(str).str.strip().str.lower().str.replace("í", "i")
    return s.map({"si": 1, "1": 1, "true": 1, "no": 0, "0": 0, "false": 0})


def _parse_fecha(series):
    dt = pd.to_datetime(series, format="%d-%m-%Y %H:%M:%S", errors="coerce")
    return dt.where(dt.dt.year >= 2010)


def _norm_str(series):
    return series.astype(str).str.strip().str.upper()


def _norm_onu(series):
    return series.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)


def limpiar_licitaciones(
    raw_dir=RAW_DIR,
    solo_adjudicadas=True,
    calcular_log=True,
    max_dias=None,
    excluir_expost=True,
    log_cb=print,
):
    archivos = glob.glob(os.path.join(raw_dir, "licitaciones", "**", "*.csv"), recursive=True)
    if not archivos:
        raise FileNotFoundError(f"No se encontraron CSV de licitaciones en {raw_dir}/licitaciones")

    cols_necesarias = [
        "NroLicitacion", "NombreLicitacion", "TipoLicitacion", "Descripcion",
        "MonedaLicitacion", "MontoEstimadoLicitacion", "MontoEstimadoVisible",
        "FechaPublicacion", "FechaCierre", "FechaAdjudicacion",
        "FechaEntregaEnSoporteFisico", "EstadoLicitacion", "ContemplaObrasPublicas",
        "LicitacionInformada", "TipoAdjudicacion", "TipoConvocatoria",
        "NroEtapasLicitacion", "SubContratacion", "TomaRazonContraloria",
        "PublicidadOfertasTecnicas", "Contrato", "TiempoDuracionContrato",
        "ContratoRenovable", "ExtensionPlazo", "UnidadCompra", "UnidadCompraRUT",
        "entCode", "Sector", "RubroN1", "CodigoProductoONU", "DescripcionItem",
        "ObservacionContrato",
    ]

    dfs = []
    for ruta in archivos:
        df_tmp = pd.read_csv(
            ruta,
            sep=";",
            encoding="latin1",
            usecols=lambda c: c in cols_necesarias,
            low_memory=False,
        )
        dfs.append(df_tmp)

    df = pd.concat(dfs, ignore_index=True)
    log_cb(f"[LIC] Filas crudas leídas ({len(archivos)} archivos): {len(df)}")

    if solo_adjudicadas:
        df = df[df["EstadoLicitacion"].astype(str).str.strip().str.lower() == "adjudicada"].copy()

    df = df.drop_duplicates(subset=["NroLicitacion"], keep="first").reset_index(drop=True)

    df["UnidadCompraRUT"] = _norm_str(df["UnidadCompraRUT"])
    df["CodigoProductoONU"] = _norm_onu(df["CodigoProductoONU"])

    df["FechaPublicacion"] = _parse_fecha(df["FechaPublicacion"])
    df["FechaCierre"] = _parse_fecha(df["FechaCierre"])
    df["FechaAdjudicacion"] = _parse_fecha(df["FechaAdjudicacion"])
    df["FechaEntregaEnSoporteFisico"] = _parse_fecha(df["FechaEntregaEnSoporteFisico"])

    df["duracion_dias"] = (df["FechaAdjudicacion"] - df["FechaPublicacion"]).dt.total_seconds() / 86400.0
    if solo_adjudicadas:
        df = df[df["duracion_dias"].notna() & (df["duracion_dias"] > 0)].copy()

    if max_dias is not None and max_dias > 0:
        antes = len(df)
        df = df[df["duracion_dias"].isna() | (df["duracion_dias"] <= max_dias)].copy()
        log_cb(f"[FILTRO] Outliers > {max_dias} días removidos: {antes - len(df)}")

    if calcular_log:
        df["log_duracion"] = np.log(df["duracion_dias"].where(df["duracion_dias"] > 0))

    monto_str = (
        df["MontoEstimadoLicitacion"].astype(str)
        .str.replace(".", "", regex=False)
        .str.replace(",", ".", regex=False)
    )
    df["MontoEstimadoNum"] = pd.to_numeric(monto_str, errors="coerce")

    nativas_sino = [
        "MontoEstimadoVisible", "Contrato", "TomaRazonContraloria",
        "SubContratacion", "ExtensionPlazo", "ContemplaObrasPublicas",
        "ContratoRenovable", "PublicidadOfertasTecnicas", "LicitacionInformada",
    ]
    for col in nativas_sino:
        if col in df.columns:
            df[f"bin_{col}"] = _to_bool(df[col])

    df["bin_ConvocatoriaAbierta"] = (
        df["TipoConvocatoria"].astype(str).str.strip().str.lower() == "abierta"
    ).astype(int)
    df["bin_DosOMasEtapas"] = (
        df["NroEtapasLicitacion"].astype(str).str.strip().str.lower().str.contains("dos|2|más|mas", regex=True)
    ).astype(int)

    df["bin_EsServicio"] = df["RubroN1"].astype(str).str.lower().str.contains("servicio", regex=True).astype(int)
    df["bin_LicitacionMayor"] = df["TipoLicitacion"].astype(str).str.upper().str.contains(r"\(LP\)|\(LQ\)|\(LR\)", regex=True).astype(int)
    df["bin_AdjudicacionMultiple"] = df["TipoAdjudicacion"].astype(str).str.lower().str.contains("multiple|múltiple", regex=True).astype(int)
    df["bin_MonedaExtranjera"] = (df["MonedaLicitacion"].astype(str).str.strip().str.upper() != "CLP").astype(int)
    df["bin_SoporteFisico"] = df["FechaEntregaEnSoporteFisico"].notna().astype(int)
    df["bin_PublicadaFinAno"] = df["FechaPublicacion"].dt.month.isin([11, 12]).astype(int)

    if excluir_expost:
        df = df.drop(columns=["ExtensionPlazo", "bin_ExtensionPlazo"], errors="ignore")
        log_cb("[INFO] Variables ex-post (ExtensionPlazo) excluidas.")

    log_cb(f"[LIC] Licitaciones únicas tras limpieza: {len(df)}")
    return df


def agregar_features_oc_historicas(df_lic, raw_dir=RAW_DIR, percentil=75, log_cb=print):
    patrones = {
        "compra_agil": os.path.join(raw_dir, "ordenes_compra", "**", "*CompraAgil*.csv"),
        "convenio_marco": os.path.join(raw_dir, "ordenes_compra", "**", "*ConvenioMarco*.csv"),
        "trato_directo": os.path.join(raw_dir, "ordenes_compra", "**", "*TratoDirecto*.csv"),
        "oc_licitacion": os.path.join(raw_dir, "ordenes_compra", "**", "*OCLicitacion*.csv"),
    }

    oc_chunks = []
    conv_chunks = []

    for tipo, patron in patrones.items():
        for ruta in glob.glob(patron, recursive=True):
            tmp = pd.read_csv(
                ruta,
                sep=";",
                encoding="latin1",
                usecols=lambda c: c in ["codigoOC", "FechaEnvioOC", "UnidadCompraRUT", "CodigoProductoONU"],
                low_memory=False,
            )
            tmp["FechaEnvioOC"] = _parse_fecha(tmp["FechaEnvioOC"])
            tmp = tmp.dropna(subset=["FechaEnvioOC", "UnidadCompraRUT"])
            if tmp.empty:
                continue

            tmp["UnidadCompraRUT"] = _norm_str(tmp["UnidadCompraRUT"])

            if tipo in ("convenio_marco", "compra_agil") and "CodigoProductoONU" in tmp.columns:
                sub = tmp.dropna(subset=["CodigoProductoONU"]).copy()
                sub["CodigoProductoONU"] = _norm_onu(sub["CodigoProductoONU"])
                conv_chunks.append(
                    sub.groupby(["UnidadCompraRUT", "CodigoProductoONU"], as_index=False)["FechaEnvioOC"].min()
                )

            oc_uniq = tmp.drop_duplicates(subset=["codigoOC"])[["codigoOC", "FechaEnvioOC", "UnidadCompraRUT"]].copy()
            oc_uniq["tipo_oc"] = tipo
            oc_chunks.append(oc_uniq)

    if not oc_chunks:
        log_cb("[WARN] No se encontraron CSV de Órdenes de Compra. Se omiten features históricas.")
        return df_lic

    df_oc = pd.concat(oc_chunks, ignore_index=True).drop_duplicates(subset=["codigoOC"])
    df_oc["periodo"] = df_oc["FechaEnvioOC"].dt.to_period("M")

    resumen = (
        df_oc.groupby(["UnidadCompraRUT", "periodo"])
        .agg(
            n_oc_mes=("codigoOC", "count"),
            n_td_mes=("tipo_oc", lambda s: (s == "trato_directo").sum()),
        )
        .reset_index()
        .sort_values(["UnidadCompraRUT", "periodo"])
    )
    resumen["prop_td_mes"] = resumen["n_td_mes"] / resumen["n_oc_mes"]
    resumen["periodo_join"] = (resumen["periodo"] + 1).astype(str)

    q = percentil / 100.0
    p_oc = resumen["n_oc_mes"].quantile(q)
    p_td = resumen["prop_td_mes"].quantile(q)
    resumen["bin_UnidadAltaCargaOC"] = (resumen["n_oc_mes"] >= p_oc).astype(int)
    resumen["bin_UnidadUsaTratoDirecto"] = (resumen["prop_td_mes"] >= p_td).astype(int)

    df_lic["periodo_join"] = df_lic["FechaPublicacion"].dt.to_period("M").astype(str)
    df_lic = df_lic.merge(
        resumen[["UnidadCompraRUT", "periodo_join", "bin_UnidadAltaCargaOC", "bin_UnidadUsaTratoDirecto"]],
        on=["UnidadCompraRUT", "periodo_join"],
        how="left",
    ).drop(columns=["periodo_join"])

    if conv_chunks:
        conv_agil = (
            pd.concat(conv_chunks, ignore_index=True)
            .groupby(["UnidadCompraRUT", "CodigoProductoONU"], as_index=False)["FechaEnvioOC"]
            .min()
            .rename(columns={"FechaEnvioOC": "primera_fecha_conv_agil"})
        )
        df_lic = df_lic.merge(conv_agil, on=["UnidadCompraRUT", "CodigoProductoONU"], how="left")
        df_lic["bin_CompraEnConvenioPrevio"] = (
            df_lic["primera_fecha_conv_agil"].notna()
            & (df_lic["primera_fecha_conv_agil"] < df_lic["FechaPublicacion"])
        ).astype(int)
        df_lic = df_lic.drop(columns=["primera_fecha_conv_agil"])

    log_cb(f"[OC] Features históricas agregadas (umbral P{percentil}, {len(df_oc)} OC únicas).")
    return df_lic


def clasificar_texto_ollama(df_lic, out_dir=OUT_DIR, model=OLLAMA_MODEL, max_items=None, log_cb=print):
    cache_path = os.path.join(out_dir, "ollama_cache.json")
    cache = {}
    if os.path.exists(cache_path):
        with open(cache_path, "r", encoding="utf-8") as f:
            cache = json.load(f)

    def _consultar(texto):
        prompt = (
            "Clasifica la siguiente licitación pública de Chile en un objeto JSON estricto "
            "con valores enteros 0 o 1 para estas claves:\n"
            '- "incluye_comodato": 1 si exige equipos/dispensadores en comodato.\n'
            '- "suministro_recurrente": 1 si es suministro/convenio por meses o entregas periódicas (0 si es compra puntual).\n'
            '- "urgencia_critica": 1 si menciona urgencia, falla, mantención correctiva o continuidad crítica.\n'
            '- "requiere_instalacion": 1 si exige instalación, habilitación, capacitación o visita a terreno.\n'
            '- "alta_especificidad": 1 si exige normas ISO/sanitarias, certificaciones o anexos técnicos estrictos.\n\n'
            f"Texto: {texto[:1500]}"
        )
        resp = requests.post(
            OLLAMA_URL,
            json={"model": model, "prompt": prompt, "stream": False, "format": "json"},
            timeout=90,
        )
        resp.raise_for_status()
        return json.loads(resp.json()["response"])

    textos = {
        nid: f"{nom} | {desc} | {item}"
        for nid, nom, desc, item in zip(
            df_lic["NroLicitacion"],
            df_lic.get("NombreLicitacion", ""),
            df_lic.get("Descripcion", ""),
            df_lic.get("DescripcionItem", ""),
        )
    }
    pendientes = [nid for nid in textos if nid not in cache]
    if max_items and max_items > 0:
        pendientes = pendientes[:max_items]

    log_cb(f"[OLLAMA] Modelo: {model} | Pendientes a clasificar: {len(pendientes)}")
    for i, nid in enumerate(pendientes, start=1):
        try:
            cache[nid] = _consultar(textos[nid])
        except Exception as e:
            log_cb(f"[OLLAMA ERROR] {nid}: {e}")
            continue

        if i % 25 == 0 or i == len(pendientes):
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False)
            log_cb(f"[OLLAMA] {i}/{len(pendientes)} procesados")

    claves = [
        "incluye_comodato", "suministro_recurrente", "urgencia_critica",
        "requiere_instalacion", "alta_especificidad",
    ]
    for k in claves:
        df_lic[f"llm_{k}"] = df_lic["NroLicitacion"].map(
            lambda nid: cache[nid].get(k) if isinstance(cache.get(nid), dict) else None
        )

    return df_lic


def revisar_baja_varianza(df, umbral=0.02, descartar=False, log_cb=print):
    cols_bin = [c for c in df.columns if c.startswith(("bin_", "llm_"))]
    marcadas = []
    for col in cols_bin:
        s = df[col].dropna()
        if s.empty:
            marcadas.append(col)
            continue
        p = s.mean()
        if p < umbral or p > (1 - umbral):
            log_cb(f"[BAJA VARIANZA] {col}: p={p:.4f}")
            marcadas.append(col)

    if descartar and marcadas:
        df = df.drop(columns=marcadas, errors="ignore")
        log_cb(f"[INFO] Descartadas por baja varianza (<{umbral:.1%}): {', '.join(marcadas)}")
    elif marcadas:
        log_cb(f"[INFO] Sugeridas para revisar (<{umbral:.1%}): {', '.join(marcadas)}")

    return df


def ejecutar_pipeline(
    raw_dir=RAW_DIR,
    out_dir=OUT_DIR,
    solo_adjudicadas=True,
    calcular_log=True,
    max_dias=None,
    excluir_expost=True,
    incluir_oc=True,
    percentil_oc=75,
    descartar_baja_varianza=False,
    umbral_varianza=0.02,
    usar_ollama=False,
    ollama_model=OLLAMA_MODEL,
    ollama_max=None,
    formato_salida="parquet",
    log_cb=print,
):
    os.makedirs(out_dir, exist_ok=True)
    df = limpiar_licitaciones(
        raw_dir=raw_dir,
        solo_adjudicadas=solo_adjudicadas,
        calcular_log=calcular_log,
        max_dias=max_dias,
        excluir_expost=excluir_expost,
        log_cb=log_cb,
    )

    if incluir_oc:
        df = agregar_features_oc_historicas(df, raw_dir=raw_dir, percentil=percentil_oc, log_cb=log_cb)

    if usar_ollama:
        df = clasificar_texto_ollama(df, out_dir=out_dir, model=ollama_model, max_items=ollama_max, log_cb=log_cb)

    df = revisar_baja_varianza(df, umbral=umbral_varianza, descartar=descartar_baja_varianza, log_cb=log_cb)

    guardados = []
    if formato_salida in ("parquet", "ambos"):
        ruta = os.path.join(out_dir, f"{ARCHIVO_SALIDA}.parquet")
        df.to_parquet(ruta, index=False)
        guardados.append(ruta)
    if formato_salida in ("csv", "ambos"):
        ruta = os.path.join(out_dir, f"{ARCHIVO_SALIDA}.csv")
        df.to_csv(ruta, sep=";", index=False, encoding="utf-8-sig")
        guardados.append(ruta)

    log_cb(f"[OK] {len(df)} filas x {len(df.columns)} columnas -> {', '.join(guardados)}")
    return df


if __name__ == "__main__":
    ejecutar_pipeline()