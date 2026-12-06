<div align="center">
  <img src="docs/banner.svg" alt="MLO UBI Extractor" width="100%">
</div>

# MLO UBI Extractor

**Abre un mapeo de FiveM y obtén la ubicación exacta de cada MLO, lista para copiar y pegar.**

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D6?logo=windows&logoColor=white)](#)
[![Sin conexión](https://img.shields.io/badge/100%25-offline-22C55E)](#)
[![Licencia](https://img.shields.io/badge/Licencia-MIT-22C55E)](LICENSE)

---

## Vista rápida

![Interfaz del extractor](docs/ui.png)

---

## Qué hace

- Abre mapeos en **`.zip`, `.rar`, `.7z`** o una **carpeta** ya descomprimida.
- Busca archivos `.ymap` y `.ytyp`, incluidos los comprimidos **RSC7**.
- Extrae las coordenadas **X, Y, Z** de cada MLO y su información útil.
- Muestra el resultado en una tabla y en texto listo para copiar.
- Permite **copiar todo**, **copiar la selección** o **guardar un `.txt`**.
- Funciona **sin GTA V instalado** y **sin conexión a internet**: todo se procesa en tu PC.
- Arrastra un ZIP/RAR sobre el `.exe` para abrirlo directamente.
- Incluye modo **CLI** para automatizar análisis.

---

## Requisitos

### Usar el ejecutable

- Windows 10 u 11.
- Nada más. El `.exe` es autónomo.

### Ejecutar desde el código

- Python 3.10 o superior.
- Sin dependencias externas: solo la librería estándar.
- PyInstaller solo si quieres compilar el `.exe`.

---

## Instalación

```bash
git clone https://github.com/DevAlezzinMontana/mlo-ubi-extractor.git
cd mlo-ubi-extractor
python app.py
```

También puedes usar `run.bat` en Windows.

### Compilar el ejecutable

```bash
build_exe.bat
```

El resultado queda en `dist/ExtractorUBI.exe`. El script instala PyInstaller si hace falta y usa `version_info.txt` y el icono del proyecto.

---

## Uso

### Interfaz

1. Pulsa **ZIP / RAR** y elige el archivo, o **Carpeta** si ya lo descomprimiste.
2. Pulsa **SACAR DIRECCIÓN**.
3. En la tabla verás cada MLO con sus coordenadas.
4. Abajo tienes el resultado listo para copiar:
   - **Copiar todo**
   - **Copiar seleccionado**
   - **Guardar .txt**

### Línea de comandos

```bash
python app.py --scan "C:\ruta\mapeo.zip" --modo completo --salida ubicaciones.txt
```

| Opción | Descripción |
|---|---|
| `--scan RUTA` | Analiza sin abrir la interfaz. |
| `--modo` | `completo`, `coordenadas` o `mlo` (según `extractor/output.py`). |
| `--salida` | Guarda el resultado en un `.txt`. |
| `--auto` | Inicia el análisis al abrir la interfaz. |
| `ruta` | Abre directamente ese ZIP/RAR/carpeta en la interfaz. |

### Ejemplo de salida

```text
MLO: mp_apartment_01
Ubicación: -42.15, 591.72, 79.21
```

---

## Cómo funciona

1. **Archivos**: detecta el tipo de contenedor y extrae solo lo necesario a una carpeta temporal.
2. **RSC7**: descomprime el recurso si está en formato comprimido de Rockstar.
3. **YMAP / YTYP**: lee la definición del mapa y la lista de tipos para localizar cada MLO.
4. **Salida**: normaliza nombres, coordenadas y formato para que puedas pegarlo en tu TXT, script o comando.

El análisis se ejecuta en segundo plano para que la interfaz no se bloquee.

---

## Estructura

```text
mlo-ubi-extractor/
├─ app.py                  # Interfaz Tkinter + CLI
├─ extractor/
│  ├─ archives.py          # ZIP / RAR / 7z
│  ├─ rsc7.py              # Recursos comprimidos de GTA V
│  ├─ scanner.py           # Orquestación del análisis
│  ├─ ymap.py              # Lectura de .ymap
│  ├─ ytyp.py              # Lectura de .ytyp
│  ├─ joaat.py             # Hashes de nombres
│  └─ output.py            # Formatos de salida
├─ tests/
├─ assets/
├─ build_exe.bat
├─ ExtractorUBI.spec
└─ version_info.txt
```

---

## Pruebas

```bash
python -m unittest discover -s tests -v
```

Las pruebas construyen fixtures YMAP/YTYP/RSC7 propios; no necesitan archivos del juego.

---

## Aviso legal

Esta herramienta no incluye ni distribuye archivos, modelos o recursos de GTA V. Úsala solo con contenido que puedas analizar legalmente.

*Grand Theft Auto V* y *FiveM* son marcas de sus respectivos propietarios. Este proyecto no está afiliado a Rockstar Games, Take-Two Interactive ni Cfx.re.

---

## Licencia

Distribuido bajo licencia **MIT**. Consulta [LICENSE](LICENSE).

<div align="center">

**© 2026 AlezzinMontana.DLL**

Hecho por [AlezzinMontana.DLL](https://github.com/DevAlezzinMontana)

</div>
