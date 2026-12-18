import os
import requests
import py7zr


def descargar_y_extraer(url, ruta_7z, carpeta_destino):
    if os.path.isdir(carpeta_destino) and os.listdir(carpeta_destino):
        print(f"[EXISTE] {carpeta_destino}")
        return True

    respuesta = requests.get(url, stream=True, timeout=60)
    if respuesta.status_code != 200:
        print(f"[SKIP] {respuesta.status_code} -> {url}")
        return False

    os.makedirs(carpeta_destino, exist_ok=True)
    with open(ruta_7z, "wb") as f:
        for chunk in respuesta.iter_content(chunk_size=1024 * 1024):
            if chunk:
                f.write(chunk)

    with py7zr.SevenZipFile(ruta_7z, mode="r") as archivo:
        archivo.extractall(path=carpeta_destino)

    os.remove(ruta_7z)
    print(f"[OK] Extraído en {carpeta_destino}")
    return True


def main():
    os.makedirs(CARPETA_SALIDA, exist_ok=True)
    for nombre_tipo, subdominio in TIPOS_REPORTE.items():
        for sector in SECTORES:
            for año in AÑOS:
                for semestre in SEMESTRES:
                    url = f"https://{subdominio}.mercadopublico.cl/sector/{año}/{semestre}/{sector}.7z"
                    destino = os.path.join(CARPETA_SALIDA, nombre_tipo, sector, f"{año}_{semestre}")
                    ruta_7z = os.path.join(CARPETA_SALIDA, f"{nombre_tipo}_{sector}_{año}_{semestre}.7z")

                    try:
                        descargar_y_extraer(url, ruta_7z, destino)
                    except Exception as e:
                        print(f"[ERROR] {url} -> {e}")


if __name__ == "__main__":
    main()