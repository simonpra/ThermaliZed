import tkinter as tk
from tkinter import ttk
from src.core.plugin_base import SystemComponent
from src.gui.components import Button, Frame, Scrollbar
from src.gui.theme import FONTS, SIDEBAR_PALETTE

class ConsoleFrame(tk.Frame):
    """
    Debugging console component. Listens to 'LOG_MESSAGE' events and provides a 
    collapsible text interface at the bottom of the screen to track system status.
    """
    def __init__(self, parent, context, **kwargs):
        kwargs.setdefault('bg', SIDEBAR_PALETTE["CONSOLE_BG"])
        kwargs.setdefault('bd', 0)
        kwargs.setdefault('highlightthickness', 0)
        super().__init__(parent, **kwargs)
        self.context = context
        self.is_expanded = False
        self.container = parent
        
        # Subscribe to logs
        self.context.event_bus.subscribe('LOG_MESSAGE', self._on_log)

        # 1px top border line
        tk.Frame(
            self,
            height=1,
            bg=SIDEBAR_PALETTE["CONSOLE_BORDER"],
            bd=0,
            highlightthickness=0,
        ).pack(side=tk.TOP, fill=tk.X)

        # Inner container
        self.inner = tk.Frame(self, bg=SIDEBAR_PALETTE["CONSOLE_BG"], padx=10, pady=6)
        self.inner.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.inner.columnconfigure(1, weight=1)
        
        # Toggle Button
        self.toggle_btn = Button(
            self.inner,
            variant="icon",
            icon="chevron_up",
            icon_size=13,
            command=self._toggle,
        )
        self.toggle_btn.grid(row=0, column=0, sticky=tk.N, padx=(0, 8))
        
        # Minimized Label
        self.status_var = tk.StringVar(value="Ready.")
        self.status_label = tk.Label(
            self.inner,
            textvariable=self.status_var,
            bg=SIDEBAR_PALETTE["CONSOLE_BG"],
            fg=SIDEBAR_PALETTE["CONSOLE_STATUS_FG"],
            font=FONTS["mono"],
            anchor=tk.W,
        )
        self.status_label.grid(row=0, column=1, sticky=tk.EW)
        
        # Expanded Text Area (Hidden by default)
        self.text_frame = tk.Frame(
            self.inner,
            bg=SIDEBAR_PALETTE["CONSOLE_TEXT_BG"],
            highlightthickness=1,
            highlightbackground=SIDEBAR_PALETTE["CONSOLE_BORDER"],
            bd=0,
        )
        self.text_area = tk.Text(
            self.text_frame,
            height=8,
            state='disabled',
            bg=SIDEBAR_PALETTE["CONSOLE_TEXT_BG"],
            fg=SIDEBAR_PALETTE["TEXT_BODY"],
            selectbackground=SIDEBAR_PALETTE["SELECTION_BG"],
            selectforeground=SIDEBAR_PALETTE["TEXT_PRIMARY"],
            relief='flat',
            borderwidth=0,
            highlightthickness=0,
            padx=8,
            pady=6,
            font=FONTS["mono"],
        )
        self.scrollbar = Scrollbar(
            self.text_frame,
            command=self.text_area.yview,
            style="Sidebar.Vertical.TScrollbar",
        )
        self.text_area.configure(yscrollcommand=self.scrollbar.set)
        
        self.text_area.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # The console is mounted last: show what was logged before it existed
        for message in getattr(context, 'log_history', ()):
            self._on_log(message)

    def _adjust_paned_sash(self):
        """Resize ancestor ttk.PanedWindow so expanded/collapsed console shows cleanly."""
        paned = None
        cur = self.master
        while cur is not None:
            if isinstance(cur, ttk.PanedWindow):
                paned = cur
                break
            cur = getattr(cur, "master", None)
        if paned is None or not paned.winfo_exists():
            return
        self.update_idletasks()
        total_h = paned.winfo_height()
        if total_h <= 1:
            return
        desired_h = self.winfo_reqheight()
        if desired_h > 0:
            paned.sashpos(0, max(120, total_h - desired_h))

    def _toggle(self):
        self.is_expanded = not self.is_expanded
        if self.is_expanded:
            self.toggle_btn.configure(icon="chevron_down")
            self.status_label.grid_remove()
            self.text_frame.grid(row=0, column=1, sticky=tk.NSEW)
            self.inner.rowconfigure(0, weight=1)
            self.text_area.yview_moveto(1)
        else:
            self.toggle_btn.configure(icon="chevron_up")
            self.text_frame.grid_remove()
            self.status_label.grid()
            self.inner.rowconfigure(0, weight=0)
        self._adjust_paned_sash()


    def _on_log(self, message):
        if not self.winfo_exists():
            return

        # Update collapsed state
        self.status_var.set(str(message))
        
        # Update expanded state
        self.text_area.config(state='normal')
        self.text_area.insert(tk.END, str(message) + "\n")
        self.text_area.see(tk.END)
        self.text_area.config(state='disabled')

    def cleanup(self):
        """Unsubscribe from log events."""
        self.context.event_bus.unsubscribe('LOG_MESSAGE', self._on_log)


class PluginClass(SystemComponent):
    """Core console plugin."""
    def on_load(self, context):
        self.context = context
        self.console = None

    def on_unload(self, context):
        if self.console is not None:
            self.console.cleanup()

    def get_ui(self, parent_widget, zone):
        if zone == 'bottom_bar':
            # wrapper = Frame(parent_widget, borderwidth=0, relief="flat", padding=0)
            self.console = ConsoleFrame(parent_widget, self.context)
            self.console.pack(fill=tk.BOTH, expand=True)
            return self.console
        return None
