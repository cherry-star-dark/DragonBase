from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import messagebox

APP_NAME = "DragonBase Studio"
STUDIO_URL = "http://127.0.0.1:8765"
BG = "#0d1215"
SIDEBAR = "#0a1013"
PANEL = "#121b20"
PANEL_ALT = "#162126"
BORDER = "#293940"
TEXT = "#e7eef0"
MUTED = "#8b9ba2"
RED = "#d7193f"
RED_HOVER = "#bd1437"
GREEN = "#36c98f"
AMBER = "#e5ad67"


def app_root() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2]


def run_script(name: str, wait: bool = True, interactive: bool = False):
    script = app_root() / "scripts" / name
    if not script.is_file():
        raise RuntimeError(f"No se encontró el script: {script}")
    command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if interactive:
        return subprocess.Popen(command, cwd=app_root(),
                                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    return subprocess.run(command, cwd=app_root(), text=True, capture_output=True,
                          check=False, creationflags=flags) if wait else subprocess.Popen(
                              command, cwd=app_root(), creationflags=flags)


class Launcher:
    """Modern local control center. All actions still call the original PowerShell scripts."""

    def __init__(self) -> None:
        self.root_dir = app_root()
        self.root = tk.Tk()
        self.root.title("DragonBase Studio · PostgreSQL 19")
        self.root.geometry("1100x720")
        self.root.minsize(900, 620)
        self.root.configure(bg=BG)
        self.root.option_add("*Font", ("Segoe UI", 9))
        icon = self.root_dir / "DragonBase_Dragon_Icon.ico"
        if icon.exists():
            try:
                self.root.iconbitmap(str(icon))
            except tk.TclError:
                pass
        self.status = tk.StringVar(value="Preparando entorno local…")
        self.api_state = tk.StringVar(value="Comprobando API…")
        self.pg_state = tk.StringVar(value="PostgreSQL 19 nativo")
        self.path_state = tk.StringVar(value=str(Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "DragonBase"))
        self._image = None
        self._build()
        self.root.after(900, self._refresh_api)

    def _label(self, parent, text, *, fg=TEXT, size=9, bold=False, **kwargs):
        return tk.Label(parent, text=text, bg=kwargs.pop("bg", parent.cget("bg")),
                        fg=fg, font=("Segoe UI", size, "bold" if bold else "normal"),
                        anchor=kwargs.pop("anchor", "w"), **kwargs)

    def _button(self, parent, label, command, *, primary=False, compact=False, fill=True):
        bg = RED if primary else PANEL_ALT
        active = RED_HOVER if primary else "#203038"
        btn = tk.Button(
            parent, text=label, command=lambda: self._async(command),
            bg=bg, fg="#ffffff" if primary else TEXT, activebackground=active,
            activeforeground="#ffffff", relief="flat", bd=0,
            highlightthickness=1, highlightbackground=(RED if primary else BORDER),
            highlightcolor=(RED if primary else BORDER),
            font=("Segoe UI Semibold", 9), padx=13 if not compact else 10,
            pady=10 if not compact else 7, cursor="hand2",
        )
        return btn

    def _card(self, parent, title, value, detail, accent=GREEN):
        frame = tk.Frame(parent, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        tk.Frame(frame, bg=accent, width=3).pack(side="left", fill="y")
        body = tk.Frame(frame, bg=PANEL)
        body.pack(side="left", fill="both", expand=True, padx=14, pady=12)
        self._label(body, title.upper(), fg=MUTED, size=8, bold=True).pack(anchor="w")
        self._label(body, value, fg=TEXT, size=16, bold=True).pack(anchor="w", pady=(5, 2))
        self._label(body, detail, fg=MUTED, size=8).pack(anchor="w")
        return frame

    def _build(self) -> None:
        outer = tk.Frame(self.root, bg=BG)
        outer.pack(fill="both", expand=True)

        # Left navigation
        side = tk.Frame(outer, bg=SIDEBAR, width=228, highlightbackground=BORDER, highlightthickness=1)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        brand = tk.Frame(side, bg=SIDEBAR)
        brand.pack(fill="x", padx=18, pady=(22, 17))
        logo = self.root_dir / "DragonBase_Dragon_Icon.png"
        if logo.exists():
            try:
                self._image = tk.PhotoImage(file=str(logo))
                factor = max(1, self._image.width() // 38)
                self._image = self._image.subsample(factor, factor) if factor > 1 else self._image
                tk.Label(brand, image=self._image, bg=SIDEBAR).pack(side="left", padx=(0, 9))
            except tk.TclError:
                self._image = None
        self._label(brand, "DragonBase", fg=TEXT, size=19, bold=True).pack(side="left")
        self._label(side, "WORKSPACE", fg="#71838b", size=8, bold=True).pack(anchor="w", padx=18, pady=(0, 7))

        workspace = tk.Frame(side, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        workspace.pack(fill="x", padx=12)
        workspace_line = tk.Frame(workspace, bg=PANEL)
        workspace_line.pack(fill="x", padx=10, pady=10)
        tk.Label(workspace_line, text="DB", bg="#28121a", fg="#ff8194",
                 font=("Segoe UI Semibold", 9), width=3, height=1).pack(side="left", padx=(0, 8))
        info = tk.Frame(workspace_line, bg=PANEL)
        info.pack(side="left", fill="x", expand=True)
        self._label(info, "DragonBase local", fg=TEXT, size=9, bold=True).pack(anchor="w")
        self._label(info, "PostgreSQL 19 · Windows", fg=MUTED, size=8).pack(anchor="w", pady=(2, 0))

        self._label(side, "GENERAL", fg="#71838b", size=8, bold=True).pack(anchor="w", padx=18, pady=(22, 7))
        self._side_action(side, "  Panel de control", self.open_dashboard, selected=True)
        self._side_action(side, "  Abrir Studio", self.open_studio)
        self._label(side, "OPERACIÓN", fg="#71838b", size=8, bold=True).pack(anchor="w", padx=18, pady=(20, 7))
        self._side_action(side, "  Crear respaldo", self.backup)
        self._side_action(side, "  Ver registros", self.logs)
        self._label(side, "CONFIGURACIÓN", fg="#71838b", size=8, bold=True).pack(anchor="w", padx=18, pady=(20, 7))
        self._side_action(side, "  Configurar credenciales", self.configure)
        self._side_action(side, "  Ver llave local", self.key)
        self._side_action(side, "  Prueba del motor", self.smoke)

        spacer = tk.Frame(side, bg=SIDEBAR)
        spacer.pack(fill="both", expand=True)
        tk.Frame(side, bg=BORDER, height=1).pack(fill="x", padx=12)
        self._label(side, "DragonBase Studio  ·  v0.10.0", fg="#74858d", size=8).pack(anchor="w", padx=17, pady=13)

        # Main workspace
        main = tk.Frame(outer, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        top = tk.Frame(main, bg="#0e1519", height=54, highlightbackground=BORDER, highlightthickness=1)
        top.pack(fill="x")
        top.pack_propagate(False)
        self._label(top, "Inicio   /   Panel de control", fg="#9aa9af", size=9).pack(side="left", padx=22)
        tk.Label(top, textvariable=self.status, bg="#0e1519", fg="#a8b7bd",
                 font=("Segoe UI", 8), anchor="w").pack(side="left", padx=(18, 0))
        tk.Label(top, text="LOCAL", bg="#241b12", fg=AMBER,
                 font=("Segoe UI Semibold", 8), padx=8, pady=4).pack(side="right", padx=20)
        self._label(top, "Entorno", fg=MUTED, size=8).pack(side="right", padx=(0, 7))

        content = tk.Frame(main, bg=BG)
        content.pack(fill="both", expand=True, padx=25, pady=23)
        heading = tk.Frame(content, bg=BG)
        heading.pack(fill="x")
        titles = tk.Frame(heading, bg=BG)
        titles.pack(side="left", fill="x", expand=True)
        self._label(titles, "Panel de control", fg=TEXT, size=23, bold=True).pack(anchor="w")
        self._label(titles, "Administra tu motor PostgreSQL 19 y las herramientas locales de DragonBase.",
                    fg=MUTED, size=9).pack(anchor="w", pady=(4, 0))
        self._button(heading, "Abrir Studio ↗", self.open_studio, primary=True, fill=False).pack(side="right", anchor="center")

        hero = tk.Frame(content, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        hero.pack(fill="x", pady=(22, 14))
        accent = tk.Frame(hero, bg=RED, width=4)
        accent.pack(side="left", fill="y")
        hero_body = tk.Frame(hero, bg=PANEL)
        hero_body.pack(side="left", fill="both", expand=True, padx=18, pady=17)
        hero_top = tk.Frame(hero_body, bg=PANEL)
        hero_top.pack(fill="x")
        hero_copy = tk.Frame(hero_top, bg=PANEL)
        hero_copy.pack(side="left", fill="x", expand=True)
        self._label(hero_copy, "MOTOR LOCAL POSTGRESQL 19", fg="#ff7187", size=8, bold=True).pack(anchor="w")
        self._label(hero_copy, "Tu entorno de datos está bajo tu control", fg=TEXT, size=17, bold=True).pack(anchor="w", pady=(6, 3))
        self._label(hero_copy, "PostgreSQL nativo · Sin Docker Desktop · Datos locales persistentes",
                    fg=MUTED, size=9).pack(anchor="w")
        actions = tk.Frame(hero_top, bg=PANEL)
        actions.pack(side="right", padx=(15, 0))
        self._button(actions, "Iniciar DragonBase", self.start, primary=True).pack(fill="x", pady=(0, 7))
        self._button(actions, "Detener API", self.stop).pack(fill="x")

        # Health cards
        self._label(content, "ESTADO DEL ENTORNO", fg="#71838b", size=8, bold=True).pack(anchor="w", pady=(8, 9))
        cards = tk.Frame(content, bg=BG)
        cards.pack(fill="x")
        self.api_card = self._card(cards, "API local", "Comprobando…", "127.0.0.1:8765", accent=AMBER)
        self.pg_card = self._card(cards, "Motor de datos", "PostgreSQL 19", "Servicio nativo de Windows")
        self.data_card = self._card(cards, "Persistencia", "Datos locales", str(self.path_state.get()))
        for i, card in enumerate((self.api_card, self.pg_card, self.data_card)):
            card.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 9, 0))
            cards.columnconfigure(i, weight=1, uniform="health")

        # Quick tools
        self._label(content, "HERRAMIENTAS", fg="#71838b", size=8, bold=True).pack(anchor="w", pady=(22, 9))
        tools = tk.Frame(content, bg=BG)
        tools.pack(fill="x")
        tool_specs = [
            ("Configurar credenciales", "Conexión local y secretos", self.configure),
            ("Crear respaldo", "Copia de seguridad de PostgreSQL", self.backup),
            ("Ver registros", "Diagnóstico de la API", self.logs),
            ("Prueba del motor", "Comprobación del servicio", self.smoke),
        ]
        for index, (title, detail, action) in enumerate(tool_specs):
            row, col = divmod(index, 2)
            card = tk.Frame(tools, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            card.grid(row=row, column=col, sticky="nsew", padx=(0 if col == 0 else 9, 0), pady=(0, 9))
            cbody = tk.Frame(card, bg=PANEL)
            cbody.pack(fill="both", expand=True, padx=13, pady=11)
            self._label(cbody, title, fg=TEXT, size=10, bold=True).pack(anchor="w")
            self._label(cbody, detail, fg=MUTED, size=8).pack(anchor="w", pady=(3, 8))
            self._button(cbody, "Abrir herramienta", action, compact=True).pack(anchor="w")
            tools.columnconfigure(col, weight=1, uniform="tool")
        footer = tk.Frame(content, bg=BG)
        footer.pack(fill="x", pady=(7, 0))
        self._label(footer, "Configuración, respaldos y datos en %LOCALAPPDATA%\\DragonBase",
                    fg="#74858d", size=8).pack(anchor="w")
        self._label(footer, "Los secretos locales no se muestran en este panel.",
                    fg="#61727a", size=8).pack(anchor="w", pady=(3, 0))

    def _side_action(self, parent, label, action, selected=False):
        btn = tk.Button(parent, text=label, command=lambda: self._async(action),
                        anchor="w", bg=("#1d252a" if selected else SIDEBAR),
                        fg=(TEXT if selected else "#aab8bd"),
                        activebackground="#1b2a30", activeforeground=TEXT,
                        relief="flat", bd=0, font=("Segoe UI Semibold" if selected else "Segoe UI", 9),
                        padx=16, pady=9, cursor="hand2")
        btn.pack(fill="x", padx=9, pady=1)
        return btn

    def _set_status(self, message: str) -> None:
        self.root.after(0, lambda: self.status.set(message))

    def _async(self, fn) -> None:
        def work() -> None:
            try:
                result = fn()
                if isinstance(result, subprocess.CompletedProcess):
                    if result.returncode:
                        raise RuntimeError((result.stderr or result.stdout or "La operación falló.")[-5000:])
                    output = (result.stdout or "Operación completada.").strip()
                    message = output[-5000:] if output else "Operación completada."
                else:
                    message = str(result or "Operación completada.")
                self.root.after(0, lambda: messagebox.showinfo(APP_NAME, message, parent=self.root))
            except Exception as exc:
                self.root.after(0, lambda: messagebox.showerror(APP_NAME, str(exc), parent=self.root))
        threading.Thread(target=work, daemon=True).start()

    def _refresh_api(self) -> None:
        def work() -> None:
            try:
                with urllib.request.urlopen(STUDIO_URL + "/api/v1/health", timeout=2) as response:
                    data = json.loads(response.read().decode("utf-8"))
                version = str(data.get("postgresql", "19"))
                self.root.after(0, lambda: self._apply_health(True, version))
            except Exception:
                self.root.after(0, lambda: self._apply_health(False, ""))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(15000, self._refresh_api)

    def _apply_health(self, online: bool, version: str) -> None:
        if online:
            self.api_state.set("En línea")
            self.pg_state.set(f"PostgreSQL {version}")
            color = GREEN
        else:
            self.api_state.set("Sin iniciar")
            self.pg_state.set("PostgreSQL 19 · local")
            color = AMBER
        # Update value labels in the health cards without changing the action scripts.
        for card, value in ((self.api_card, self.api_state.get()), (self.pg_card, self.pg_state.get())):
            labels = [w for w in card.winfo_children()]
            if labels:
                body = labels[-1]
                body_labels = [w for w in body.winfo_children()]
                if len(body_labels) >= 2:
                    body_labels[1].configure(text=value)
        self.status.set("DragonBase está en línea" if online else "API local detenida · PostgreSQL conserva los datos")

    def open_dashboard(self):
        self._set_status("Abriendo el panel de control…")
        self.root.after(0, lambda: webbrowser.open(STUDIO_URL))
        return "Se abrió DragonBase Studio en el navegador."

    def open_studio(self):
        return self.open_dashboard()

    def start(self):
        env_path = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "DragonBase" / ".env"
        if not env_path.exists():
            self.configure()
            self._set_status("Configuración requerida")
            return "Se abrió el configurador. Completa la conexión y vuelve a pulsar Iniciar DragonBase."
        self._set_status("Iniciando motor y API…")
        result = run_script("start-native.ps1")
        if result.returncode == 0:
            self._set_status("DragonBase está en línea")
            self.root.after(0, lambda: webbrowser.open(STUDIO_URL))
        return result

    def stop(self):
        self._set_status("Deteniendo API…")
        result = run_script("stop-native.ps1")
        self._set_status("API detenida · PostgreSQL y datos conservados")
        return result

    def configure(self):
        run_script("configure-native.ps1", interactive=True)
        self._set_status("Configurador abierto en una consola segura")
        return "Se abrió una consola segura para validar las credenciales y guardar la configuración local."

    def backup(self):
        run_script("backup.ps1", interactive=True)
        self._set_status("Asistente de respaldo abierto")
        return "Se abrió el asistente de respaldo PostgreSQL. Sigue las indicaciones de la consola."

    def smoke(self):
        run_script("smoke-test.ps1", interactive=True)
        self._set_status("Prueba del motor iniciada")
        return "Se abrió la prueba integral del motor."

    def logs(self):
        run_script("show-logs.ps1", interactive=True)
        self._set_status("Consola de registros abierta")
        return "Se abrió la consola de registros."

    def key(self):
        path = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "DragonBase" / ".env"
        if not path.exists():
            raise RuntimeError("No existe la configuración local. Ejecuta Configurar credenciales.")
        value = next((line.split("=", 1)[1] for line in path.read_text(encoding="utf-8-sig").splitlines()
                      if line.startswith("DRAGONBASE_ADMIN_KEY=")), "")
        if not value:
            raise RuntimeError("No se encontró la llave administrativa local.")
        return "Llave administrativa local (no compartir):\n\n" + value

    def run(self) -> None:
        self.root.mainloop()


def main() -> int:
    if len(sys.argv) > 1:
        command = sys.argv[1]
        actions = {"--start": "start-native.ps1", "--stop": "stop-native.ps1",
                   "--configure": "configure-native.ps1", "--backup": "backup.ps1",
                   "--logs": "show-logs.ps1", "--smoke": "smoke-test.ps1"}
        if command == "--key":
            path = Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "DragonBase" / ".env"
            if not path.exists():
                return 1
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                if line.startswith("DRAGONBASE_ADMIN_KEY="):
                    print(line)
                    return 0
            return 1
        script = actions.get(command)
        if script:
            result = run_script(script)
            sys.stdout.write(result.stdout or "")
            sys.stderr.write(result.stderr or "")
            return result.returncode
    Launcher().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
