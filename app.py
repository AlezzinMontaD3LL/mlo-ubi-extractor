"""Extractor de UBI de Mapeos - interfaz de escritorio.

Uso normal: ejecutar el .exe, seleccionar un ZIP/RAR/carpeta y pulsar
"SACAR DIRECCIÓN". El resultado se puede copiar o guardar como .txt.
"""

from __future__ import annotations

import argparse
import queue
import sys
import threading
import traceback
from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from extractor import __version__
from extractor.output import MODOS, formatear_placement, formatear_todo, resumen
from extractor.scanner import MloPlacement, ScanError, ScanResult, scan


# ---------------------------------------------------------------------------
# Colores y fuentes
# ---------------------------------------------------------------------------

BG = "#0b1220"
CARD = "#111c2e"
CARD2 = "#16243a"
BORDER = "#243b55"
TEXT = "#e6edf7"
MUTED = "#93a4bd"
ACCENT = "#38bdf8"
ACCENT_DARK = "#0ea5e9"
SUCCESS = "#22c55e"
WARN = "#f59e0b"
DANGER = "#ef4444"

FUENTE_UI = "Segoe UI"
FUENTE_MONO = "Consolas"


def _configurar_dpi() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _ruta_recurso(relativa: str) -> Path:
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / relativa
    return Path(__file__).resolve().parent / relativa


def _centrar(ventana: tk.Tk, ancho: int, alto: int) -> None:
    ventana.update_idletasks()
    pantalla_ancho = ventana.winfo_screenwidth()
    pantalla_alto = ventana.winfo_screenheight()
    ancho = min(ancho, max(900, pantalla_ancho - 60))
    alto = min(alto, max(620, pantalla_alto - 100))
    x = max(0, (pantalla_ancho - ancho) // 2)
    y = max(0, (pantalla_alto - alto) // 2 - 20)
    ventana.geometry(f"{ancho}x{alto}+{x}+{y}")


# ---------------------------------------------------------------------------
# Aplicacion
# ---------------------------------------------------------------------------


class App(tk.Tk):
    def __init__(
        self,
        ruta_inicial: Optional[Path] = None,
        auto: bool = False,
    ) -> None:
        super().__init__()
        self.title("Extractor de UBI de Mapeos · MLO")
        self.configure(bg=BG)
        self.minsize(920, 660)
        _centrar(self, 1160, 860)

        icono = _ruta_recurso("assets/icon.ico")
        if icono.is_file():
            try:
                self.iconbitmap(str(icono))
            except Exception:
                pass

        self.source_path: Optional[Path] = None
        self.result: Optional[ScanResult] = None
        self.row_placements: dict[str, MloPlacement] = {}
        self.queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._scanning = False
        self._poll_id: Optional[str] = None

        self.source_var = tk.StringVar(value="Ningún archivo seleccionado")
        self.status_var = tk.StringVar(value="Listo para empezar.")
        self.modo_var = tk.StringVar(value=MODOS["completo"])

        self._configurar_estilo()
        self._construir_ui()
        self.bind("<Control-o>", lambda _e: self.seleccionar_zip())
        self.bind("<Control-O>", lambda _e: self.seleccionar_zip())
        self.protocol("WM_DELETE_WINDOW", self._cerrar)

        if ruta_inicial is not None and ruta_inicial.exists():
            self._establecer_origen(ruta_inicial)
            if auto:
                self.after(400, self.iniciar_escaneo)

        self.after(200, self._ajustar_panel_inicial)

    # ------------------------------------------------------------------
    # Estilo
    # ------------------------------------------------------------------

    def _configurar_estilo(self) -> None:
        estilo = ttk.Style(self)
        try:
            estilo.theme_use("clam")
        except tk.TclError:
            pass

        estilo.configure(
            "Treeview",
            background=CARD2,
            fieldbackground=CARD2,
            foreground=TEXT,
            rowheight=28,
            borderwidth=0,
            font=(FUENTE_UI, 9),
        )
        estilo.map(
            "Treeview",
            background=[("selected", "#1d4ed8")],
            foreground=[("selected", "#ffffff")],
        )
        estilo.configure(
            "Treeview.Heading",
            background=CARD,
            foreground=MUTED,
            relief="flat",
            borderwidth=0,
            font=(FUENTE_UI, 9, "bold"),
        )
        estilo.map(
            "Treeview.Heading",
            background=[("active", CARD2)],
        )
        estilo.configure(
            "TCombobox",
            fieldbackground=CARD2,
            background=CARD2,
            foreground=TEXT,
            arrowcolor=TEXT,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
        )
        estilo.map(
            "TCombobox",
            fieldbackground=[("readonly", CARD2)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", CARD2)],
            selectforeground=[("readonly", TEXT)],
        )
        estilo.configure(
            "TProgressbar",
            background=ACCENT,
            troughcolor=CARD2,
            borderwidth=0,
            thickness=5,
        )
        estilo.configure(
            "TScrollbar",
            background=CARD2,
            troughcolor=CARD,
            borderwidth=0,
            arrowcolor=MUTED,
        )
        self.option_add("*TCombobox*Listbox.background", CARD2)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", "#1d4ed8")
        self.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    # ------------------------------------------------------------------
    # Construccion de la interfaz
    # ------------------------------------------------------------------

    def _construir_ui(self) -> None:
        principal = tk.Frame(self, bg=BG)
        principal.pack(fill="both", expand=True, padx=20, pady=16)

        self._construir_cabecera(principal)
        self._construir_selector(principal)
        self._construir_acciones(principal)
        self._construir_pie(principal)
        self._construir_resultados(principal)

    def _construir_cabecera(self, padre: tk.Widget) -> None:
        cabecera = tk.Frame(padre, bg=BG)
        cabecera.pack(fill="x", pady=(0, 14))

        izquierda = tk.Frame(cabecera, bg=BG)
        izquierda.pack(side="left", fill="x", expand=True)

        titulo = tk.Frame(izquierda, bg=BG)
        titulo.pack(anchor="w")
        tk.Label(
            titulo,
            text="EXTRACTOR DE ",
            bg=BG,
            fg=TEXT,
            font=(FUENTE_UI, 22, "bold"),
        ).pack(side="left")
        tk.Label(
            titulo,
            text="UBI",
            bg=BG,
            fg=ACCENT,
            font=(FUENTE_UI, 22, "bold"),
        ).pack(side="left")
        tk.Label(
            titulo,
            text=" DE MAPEOS",
            bg=BG,
            fg=TEXT,
            font=(FUENTE_UI, 22, "bold"),
        ).pack(side="left")

        tk.Label(
            izquierda,
            text=(
                "Saca la ubicación exacta de tus MLO desde un ZIP, RAR o "
                "carpeta. Resultado listo para copiar y pegar."
            ),
            bg=BG,
            fg=MUTED,
            font=(FUENTE_UI, 10),
        ).pack(anchor="w", pady=(2, 0))

        badge = tk.Frame(
            cabecera,
            bg=CARD2,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        badge.pack(side="right", anchor="n")
        tk.Label(
            badge,
            text=f"FiveM · GTA V   v{__version__}",
            bg=CARD2,
            fg=ACCENT,
            font=(FUENTE_UI, 9, "bold"),
            padx=12,
            pady=7,
        ).pack()

    def _tarjeta(self, padre: tk.Widget) -> tk.Frame:
        marco = tk.Frame(
            padre,
            bg=CARD,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        return marco

    def _construir_selector(self, padre: tk.Widget) -> None:
        tarjeta = self._tarjeta(padre)
        tarjeta.pack(fill="x", pady=(0, 10))
        interior = tk.Frame(tarjeta, bg=CARD)
        interior.pack(fill="x", padx=16, pady=14)

        tk.Label(
            interior,
            text="1. Selecciona el mapeo",
            bg=CARD,
            fg=TEXT,
            font=(FUENTE_UI, 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            interior,
            text="Puede ser un .zip, un .rar o una carpeta ya extraída.",
            bg=CARD,
            fg=MUTED,
            font=(FUENTE_UI, 9),
        ).pack(anchor="w", pady=(1, 10))

        fila = tk.Frame(interior, bg=CARD)
        fila.pack(fill="x")

        entrada_marco = tk.Frame(
            fila,
            bg="#0b1220",
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        entrada_marco.pack(side="left", fill="x", expand=True)

        self.source_entry = tk.Entry(
            entrada_marco,
            textvariable=self.source_var,
            state="readonly",
            readonlybackground="#0b1220",
            fg=TEXT,
            relief="flat",
            bd=0,
            font=(FUENTE_UI, 10),
            insertbackground=TEXT,
        )
        self.source_entry.pack(fill="x", padx=12, pady=10)

        self.btn_zip = self._boton(
            fila,
            "ZIP / RAR",
            self.seleccionar_zip,
            secundario=True,
        )
        self.btn_zip.pack(side="left", padx=(10, 0))
        self.btn_carpeta = self._boton(
            fila,
            "Carpeta",
            self.seleccionar_carpeta,
            secundario=True,
        )
        self.btn_carpeta.pack(side="left", padx=(8, 0))

    def _construir_acciones(self, padre: tk.Widget) -> None:
        fila = tk.Frame(padre, bg=BG)
        fila.pack(fill="x", pady=(0, 10))

        self.scan_button = self._boton(
            fila,
            "SACAR DIRECCIÓN",
            self.iniciar_escaneo,
            primario=True,
            grande=True,
        )
        self.scan_button.pack(side="left")

        tk.Label(
            fila,
            text="Formato:",
            bg=BG,
            fg=MUTED,
            font=(FUENTE_UI, 9),
        ).pack(side="left", padx=(18, 6))

        self.modo_combo = ttk.Combobox(
            fila,
            textvariable=self.modo_var,
            values=list(MODOS.values()),
            state="readonly",
            width=30,
            font=(FUENTE_UI, 9),
        )
        self.modo_combo.pack(side="left")
        self.modo_combo.bind("<<ComboboxSelected>>", self._cambio_modo)

        self.progress = ttk.Progressbar(
            fila,
            mode="indeterminate",
            length=160,
        )

        self.status_label = tk.Label(
            padre,
            textvariable=self.status_var,
            bg=BG,
            fg=MUTED,
            font=(FUENTE_UI, 9),
            anchor="w",
        )
        self.status_label.pack(fill="x", pady=(0, 8))

    def _construir_resultados(self, padre: tk.Widget) -> None:
        panel = ttk.Panedwindow(padre, orient=tk.VERTICAL)
        panel.pack(fill="both", expand=True)
        self.panel_resultados = panel

        # --- Tabla de ubicaciones ---
        tarjeta_tabla = self._tarjeta(panel)
        panel.add(tarjeta_tabla, weight=2)

        cabecera_tabla = tk.Frame(tarjeta_tabla, bg=CARD)
        cabecera_tabla.pack(fill="x", padx=16, pady=(12, 6))
        tk.Label(
            cabecera_tabla,
            text="2. Ubicaciones encontradas",
            bg=CARD,
            fg=TEXT,
            font=(FUENTE_UI, 11, "bold"),
        ).pack(side="left")
        self.warn_button = tk.Button(
            cabecera_tabla,
            text="Avisos (0)",
            command=self.mostrar_avisos,
            bg=CARD,
            fg=WARN,
            activebackground=CARD2,
            activeforeground=WARN,
            relief="flat",
            bd=0,
            font=(FUENTE_UI, 9, "underline"),
            cursor="hand2",
        )
        # Se muestra solo si hay avisos.

        marco_tabla = tk.Frame(tarjeta_tabla, bg=CARD2)
        marco_tabla.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        columnas = ("n", "mlo", "x", "y", "z", "tipo", "archivo")
        self.tree = ttk.Treeview(
            marco_tabla,
            columns=columnas,
            show="headings",
            selectmode="browse",
            height=6,
        )
        encabezados = {
            "n": "#",
            "mlo": "MLO",
            "x": "X",
            "y": "Y",
            "z": "Z",
            "tipo": "Tipo",
            "archivo": "Archivo",
        }
        anchos = {
            "n": 42,
            "mlo": 240,
            "x": 90,
            "y": 90,
            "z": 90,
            "tipo": 110,
            "archivo": 360,
        }
        for col in columnas:
            self.tree.heading(col, text=encabezados[col])
            self.tree.column(
                col,
                width=anchos[col],
                minwidth=40,
                anchor="center" if col in ("n", "x", "y", "z", "tipo") else "w",
                stretch=col in ("mlo", "archivo"),
            )

        scroll_y = ttk.Scrollbar(
            marco_tabla, orient="vertical", command=self.tree.yview
        )
        self.tree.configure(yscrollcommand=scroll_y.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._seleccion_tabla)
        self.tree.bind("<Double-1>", self._doble_clic_tabla)

        # --- Texto de salida ---
        tarjeta_salida = self._tarjeta(panel)
        panel.add(tarjeta_salida, weight=3)

        cabecera_salida = tk.Frame(tarjeta_salida, bg=CARD)
        cabecera_salida.pack(fill="x", padx=16, pady=(12, 6))
        tk.Label(
            cabecera_salida,
            text="3. Resultado listo para copiar",
            bg=CARD,
            fg=TEXT,
            font=(FUENTE_UI, 11, "bold"),
        ).pack(side="left")

        self._boton(
            cabecera_salida,
            "Guardar .txt",
            self.guardar_txt,
            secundario=True,
            pequeno=True,
        ).pack(side="right")
        self._boton(
            cabecera_salida,
            "Copiar seleccionado",
            self.copiar_seleccionado,
            secundario=True,
            pequeno=True,
        ).pack(side="right", padx=(0, 8))
        self._boton(
            cabecera_salida,
            "Copiar todo",
            self.copiar_todo,
            primario=True,
            pequeno=True,
        ).pack(side="right", padx=(0, 8))

        marco_texto = tk.Frame(tarjeta_salida, bg=CARD2)
        marco_texto.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        self.output = tk.Text(
            marco_texto,
            wrap="word",
            bg="#0b1220",
            fg=TEXT,
            insertbackground=TEXT,
            selectbackground="#1d4ed8",
            selectforeground="#ffffff",
            relief="flat",
            bd=0,
            font=(FUENTE_MONO, 10),
            padx=12,
            pady=10,
            height=10,
            state="disabled",
        )
        scroll_texto = ttk.Scrollbar(
            marco_texto, orient="vertical", command=self.output.yview
        )
        self.output.configure(yscrollcommand=scroll_texto.set)
        self.output.pack(side="left", fill="both", expand=True)
        scroll_texto.pack(side="right", fill="y")

        self._escribir_salida(
            "Selecciona un ZIP/RAR o una carpeta y pulsa SACAR DIRECCIÓN.\n\n"
            "La herramienta buscará los archivos .ymap/.ytyp y mostrará las "
            "coordenadas exactas de cada MLO."
        )

    def _construir_pie(self, padre: tk.Widget) -> None:
        pie = tk.Frame(padre, bg=BG)
        pie.pack(side="bottom", fill="x", pady=(10, 0))

        tk.Label(
            pie,
            text=(
                "Compatible con mapeos de FiveM / GTA V (RSC7). "
                "No requiere GTA V instalado.  ·  by AlezzinMontana.DLL"
            ),
            bg=BG,
            fg=MUTED,
            font=(FUENTE_UI, 8),
        ).pack(side="left")

        self.status_pie = tk.Label(
            pie,
            text="",
            bg=BG,
            fg=MUTED,
            font=(FUENTE_UI, 8),
        )
        self.status_pie.pack(side="right")

    def _ajustar_panel_inicial(self) -> None:
        """Deja más espacio al resultado que a la tabla al abrir."""
        try:
            alto = self.panel_resultados.winfo_height()
            if alto > 240:
                self.panel_resultados.sashpos(0, int(alto * 0.36))
        except (tk.TclError, AttributeError):
            pass

    # ------------------------------------------------------------------
    # Botones reutilizables
    # ------------------------------------------------------------------

    def _boton(
        self,
        padre: tk.Widget,
        texto: str,
        comando,
        primario: bool = False,
        secundario: bool = False,
        pequeno: bool = False,
        grande: bool = False,
    ) -> tk.Button:
        if primario:
            bg = ACCENT
            fg = BG
            hover = "#7dd3fc"
        else:
            bg = CARD2
            fg = TEXT
            hover = BORDER

        tamano = 12 if grande else (9 if pequeno else 10)
        padx = 22 if grande else (12 if pequeno else 14)
        pady = 12 if grande else (6 if pequeno else 8)

        boton = tk.Button(
            padre,
            text=texto,
            command=comando,
            bg=bg,
            fg=fg,
            activebackground=hover,
            activeforeground=fg,
            relief="flat",
            bd=0,
            padx=padx,
            pady=pady,
            font=(FUENTE_UI, tamano, "bold"),
            cursor="hand2",
        )

        def entrar(_evento):
            if str(boton["state"]) != "disabled":
                boton.configure(bg=hover)

        def salir(_evento):
            if str(boton["state"]) != "disabled":
                boton.configure(bg=bg)

        boton.bind("<Enter>", entrar)
        boton.bind("<Leave>", salir)
        return boton

    # ------------------------------------------------------------------
    # Seleccion de archivos
    # ------------------------------------------------------------------

    def seleccionar_zip(self) -> None:
        if self._scanning:
            return
        ruta = filedialog.askopenfilename(
            title="Selecciona el mapeo (ZIP o RAR)",
            filetypes=[
                ("Archivos comprimidos", "*.zip *.rar *.7z"),
                ("ZIP", "*.zip"),
                ("RAR", "*.rar"),
                ("7Z", "*.7z"),
                ("Todos los archivos", "*.*"),
            ],
        )
        if ruta:
            self._establecer_origen(Path(ruta))

    def seleccionar_carpeta(self) -> None:
        if self._scanning:
            return
        ruta = filedialog.askdirectory(
            title="Selecciona la carpeta del mapeo"
        )
        if ruta:
            self._establecer_origen(Path(ruta))

    def _establecer_origen(self, ruta: Path) -> None:
        if self._scanning:
            return
        self.source_path = ruta
        self.source_var.set(str(ruta))
        self.status_var.set("Listo. Pulsa SACAR DIRECCIÓN.")
        self.status_pie.configure(text="")
        self._limpiar_resultados()
        self.scan_button.configure(state="normal")

    def _limpiar_resultados(self) -> None:
        self.result = None
        self.row_placements.clear()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.warn_button.pack_forget()
        self._escribir_salida(
            "Selecciona un ZIP/RAR o una carpeta y pulsa SACAR DIRECCIÓN.\n\n"
            "La herramienta buscará los archivos .ymap/.ytyp y mostrará las "
            "coordenadas exactas de cada MLO."
        )

    # ------------------------------------------------------------------
    # Escaneo
    # ------------------------------------------------------------------

    def iniciar_escaneo(self) -> None:
        if self._scanning:
            return
        if not self.source_path.exists():
            messagebox.showwarning(
                "Falta el mapeo",
                "Primero selecciona un ZIP, RAR o una carpeta.",
                parent=self,
            )
            return

        if self.source_path.is_file() and self.source_path.suffix.lower() not in (
            ".zip",
            ".rar",
            ".7z",
            ".tar",
            ".gz",
            ".bz2",
            ".xz",
            ".tgz",
        ):
            messagebox.showwarning(
                "Formato no soportado",
                "Selecciona un archivo .zip, .rar, .7z o una carpeta ya extraída.",
                parent=self,
            )
            return

        self._scanning = True
        self.result = None
        self.row_placements.clear()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.warn_button.pack_forget()
        self._escribir_salida("Analizando el mapeo...\n")
        self.scan_button.configure(state="disabled", text="ANALIZANDO...")
        self.btn_zip.configure(state="disabled")
        self.btn_carpeta.configure(state="disabled")
        self.status_var.set("Extrayendo y leyendo archivos...")
        self.status_pie.configure(text="")
        self.progress.pack(side="right", padx=(12, 0))
        self.progress.start(12)

        # Vaciar mensajes viejos.
        while True:
            try:
                self.queue.get_nowait()
            except queue.Empty:
                break

        hilo = threading.Thread(
            target=self._trabajo_escaneo,
            args=(self.source_path,),
            daemon=True,
        )
        hilo.start()
        self._programar_poll()

    def _trabajo_escaneo(self, ruta: Path) -> None:
        try:
            resultado = scan(
                ruta,
                progreso=lambda mensaje: self.queue.put(("progress", mensaje)),
            )
            self.queue.put(("done", resultado))
        except ScanError as exc:
            self.queue.put(("error", str(exc)))
        except Exception:
            self.queue.put(
                ("error", "Error inesperado:\n" + traceback.format_exc())
            )

    def _programar_poll(self) -> None:
        if self._poll_id is not None:
            try:
                self.after_cancel(self._poll_id)
            except Exception:
                pass
        self._poll_id = self.after(100, self._poll_queue)

    def _poll_queue(self) -> None:
        self._poll_id = None
        try:
            while True:
                tipo, carga = self.queue.get_nowait()
                if tipo == "progress":
                    self.status_var.set(str(carga))
                elif tipo == "done":
                    self._finalizar_escaneo(carga)  # type: ignore[arg-type]
                elif tipo == "error":
                    self._error_escaneo(str(carga))
        except queue.Empty:
            pass

        if self._scanning:
            self._poll_id = self.after(100, self._poll_queue)

    def _finalizar_escaneo(self, resultado: ScanResult) -> None:
        self._scanning = False
        self.progress.stop()
        self.progress.pack_forget()
        self.scan_button.configure(state="normal", text="SACAR DIRECCIÓN")
        self.btn_zip.configure(state="normal")
        self.btn_carpeta.configure(state="normal")
        self.result = resultado

        for i, placement in enumerate(resultado.placements, 1):
            item = self.tree.insert(
                "",
                "end",
                values=(
                    i,
                    placement.name,
                    f"{placement.x:.3f}",
                    f"{placement.y:.3f}",
                    f"{placement.z:.3f}",
                    placement.tipo_ubicacion,
                    placement.source_file,
                ),
            )
            self.row_placements[item] = placement

        if resultado.warnings:
            self.warn_button.configure(
                text=f"Avisos ({len(resultado.warnings)})"
            )
            self.warn_button.pack(side="right")
        else:
            self.warn_button.pack_forget()

        self._escribir_salida(formatear_todo(resultado, self._modo_actual()))
        self.status_var.set(
            f"{resumen(resultado)}  ·  {resultado.stats.segundos:.2f} s"
        )
        self.status_pie.configure(
            text=(
                f"{resultado.stats.archivos} archivos · "
                f"{resultado.stats.ymaps} ymap · "
                f"{resultado.stats.ytyps} ytyp"
            )
        )

        if not resultado.placements:
            self._escribir_salida(formatear_todo(resultado, "completo"))

    def _error_escaneo(self, mensaje: str) -> None:
        self._scanning = False
        self.progress.stop()
        self.progress.pack_forget()
        self.scan_button.configure(state="normal", text="SACAR DIRECCIÓN")
        self.btn_zip.configure(state="normal")
        self.btn_carpeta.configure(state="normal")
        self.status_var.set("No se pudo analizar el mapeo.")
        self._escribir_salida(
            "ERROR\n"
            "=====\n\n"
            f"{mensaje}\n\n"
            "Revisa que el archivo no esté dañado ni protegido con contraseña."
        )
        messagebox.showerror("Error al analizar", mensaje, parent=self)

    # ------------------------------------------------------------------
    # Resultados
    # ------------------------------------------------------------------

    def _modo_actual(self) -> str:
        valor = self.modo_var.get()
        for clave, etiqueta in MODOS.items():
            if etiqueta == valor:
                return clave
        return "completo"

    def _cambio_modo(self, _evento=None) -> None:
        if not self.result:
            return
        seleccion = self.tree.selection()
        if seleccion:
            placement = self.row_placements.get(seleccion[0])
            if placement:
                self._escribir_salida(
                    formatear_placement(placement, self._modo_actual())
                )
                return
        self._escribir_salida(
            formatear_todo(self.result, self._modo_actual())
        )

    def _seleccion_tabla(self, _evento=None) -> None:
        seleccion = self.tree.selection()
        if not seleccion or not self.result:
            return
        placement = self.row_placements.get(seleccion[0])
        if not placement:
            return
        self._escribir_salida(
            formatear_placement(placement, self._modo_actual())
        )
        self.status_pie.configure(
            text=f"Seleccionado: {placement.name} · {placement.source_file}"
        )

    def _doble_clic_tabla(self, _evento=None) -> None:
        seleccion = self.tree.selection()
        if not seleccion:
            return
        placement = self.row_placements.get(seleccion[0])
        if not placement:
            return
        texto = formatear_placement(placement, "vector3")
        self._copiar(texto)
        self.status_var.set(f"Copiado: {texto}")

    def _escribir_salida(self, texto: str) -> None:
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("1.0", texto)
        self.output.configure(state="disabled")

    def _copiar(self, texto: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(texto)
        self.update_idletasks()

    def copiar_todo(self) -> None:
        texto = self.output.get("1.0", "end-1c")
        if not texto.strip():
            return
        self._copiar(texto)
        self.status_var.set("Resultado copiado al portapapeles.")

    def copiar_seleccionado(self) -> None:
        seleccion = self.tree.selection()
        if seleccion:
            placement = self.row_placements.get(seleccion[0])
            if placement:
                texto = formatear_placement(
                    placement, self._modo_actual()
                )
                self._copiar(texto)
                self.status_var.set("Ubicación seleccionada copiada.")
                return
        self.copiar_todo()

    def guardar_txt(self) -> None:
        texto = self.output.get("1.0", "end-1c")
        if not texto.strip():
            return
        ruta = filedialog.asksaveasfilename(
            title="Guardar resultado",
            defaultextension=".txt",
            filetypes=[("Archivo de texto", "*.txt"), ("Todos", "*.*")],
            initialfile="ubicaciones_mlo.txt",
        )
        if not ruta:
            return
        try:
            Path(ruta).write_text(texto, encoding="utf-8-sig")
        except OSError as exc:
            messagebox.showerror(
                "No se pudo guardar",
                f"No se pudo escribir el archivo:\n{exc}",
                parent=self,
            )
            return
        self.status_var.set(f"Guardado en: {ruta}")
        messagebox.showinfo(
            "Guardado",
            f"Resultado guardado en:\n{ruta}",
            parent=self,
        )

    def mostrar_avisos(self) -> None:
        if not self.result or not self.result.warnings:
            return
        texto = "\n\n".join(f"• {w}" for w in self.result.warnings)
        messagebox.showwarning(
            "Avisos del análisis",
            texto,
            parent=self,
        )

    # ------------------------------------------------------------------
    # Cierre
    # ------------------------------------------------------------------

    def _cerrar(self) -> None:
        if self._scanning:
            if not messagebox.askyesno(
                "Análisis en curso",
                "Todavía se está analizando el mapeo. ¿Cerrar igualmente?",
                parent=self,
            ):
                return
        self.destroy()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _configurar_consola() -> None:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv: Optional[list[str]] = None) -> int:
    _configurar_consola()
    parser = argparse.ArgumentParser(
        description="Extrae la ubicación exacta de MLO desde un ZIP/RAR/carpeta."
    )
    parser.add_argument(
        "--scan",
        metavar="RUTA",
        help="Analiza la ruta sin abrir la interfaz y muestra el resultado.",
    )
    parser.add_argument(
        "--modo",
        choices=list(MODOS.keys()),
        default="completo",
        help="Formato de salida para --scan.",
    )
    parser.add_argument(
        "--salida",
        metavar="ARCHIVO.txt",
        help="Guarda el resultado de --scan en un archivo de texto.",
    )
    parser.add_argument(
        "ruta",
        nargs="?",
        help=(
            "Ruta opcional para abrir directamente en la interfaz. "
            "También sirve para arrastrar un ZIP/RAR sobre el .exe."
        ),
    )
    parser.add_argument(
        "--auto",
        action="store_true",
        help="Inicia el análisis automáticamente al abrir la interfaz.",
    )
    args = parser.parse_args(argv)

    if args.scan:
        try:
            resultado = scan(
                args.scan,
                progreso=lambda mensaje: print(mensaje, file=sys.stderr),
            )
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        texto = formatear_todo(resultado, args.modo)
        if args.salida:
            Path(args.salida).write_text(texto, encoding="utf-8-sig")
            print(f"Guardado en: {args.salida}")
        else:
            print(texto)
        return 0

    _configurar_dpi()
    ruta_inicial = Path(args.ruta) if args.ruta else None
    app = App(ruta_inicial=ruta_inicial, auto=args.auto)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
