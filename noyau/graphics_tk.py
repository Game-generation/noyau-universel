"""A native, event-driven workshop for the C10a graphic convention.

Run ``python -m noyau.graphics_tk`` to open the workshop. ``--svg PATH``
exports the same drawing plan without importing Tk or requiring a display.
``--smoke`` opens a real window and exercises its controls for GUI CI.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

from .graphics import Scene, box_brick, snap
from .graphics_view import CanvasRenderer, RenderCache, Viewport


def demo_scene():
    scene = Scene()
    scene.catalogue.define(box_brick("bloc-entier-6x3x2", (6, 3, 2), color="#78aeb9"))
    scene.catalogue.define(box_brick("support-9x7", (9, 7, .05), color="#405768"))
    scene.place("support-9x7", at=(-1, -1, -.05), id="support")
    scene.place("bloc-entier-6x3x2", id="bloc-entier", entity_id="objet-externe-facultatif")
    scene.place("panel", at=(7, 1, 0), turns=1, id="panneau")
    scene.place("opening", at=(6.5, 4, 0), id="ouverture")
    scene.place("pipe", at=(.5, 4, .08), scale=(4, 1, 1), id="conduit")
    scene.place("cable", at=(.5, 4.5, .04), scale=(4, 1, 1), id="cable")
    scene.place("block", at=(3, 5, 0), id="petit-bloc")
    scene.place("marker", at=(5, 5, 0), id="repere")
    return scene


def demo_viewport():
    return Viewport(width=1050, height=660, scale=48, origin=(435, 170))


class Workshop:
    """Thin native host: scene ownership and selection remain local to the view."""

    def __init__(self, root, scene=None):
        # Loading the package, its geometry or the SVG exporter never loads Tk.
        import tkinter as tk
        from tkinter import ttk
        from .graphics_placement import GraphicPlacement
        from .graphics_interactions import GraphicInteractions
        from .occupancy import Bounds, OccupancyIndex, OverlapPolicy

        self._OverlapPolicy = OverlapPolicy
        self.root, self.tk = root, tk
        self.scene = demo_scene() if scene is None else scene
        # This workshop explicitly chooses its visible boxes as occupancy shapes.
        self.placement = GraphicPlacement(self.scene, OccupancyIndex(
            Bounds((-8, -8, -4), (24, 24, 16)), tolerance=1e-9))
        self.interactions = GraphicInteractions(self.placement)
        self.last_placement_result = None
        self.last_interaction_plan = None
        self._profile_selection = object()
        self.viewport = demo_viewport()
        self.selected = "bloc-entier" if any(item.id == "bloc-entier" for item in self.scene.instances()) else None
        self._drag_offset = None
        self._pan_start = None
        self.render_count = 0
        root.title("Noyau — Atelier de briques graphiques")
        root.geometry("1180x700")
        root.minsize(820, 620)
        root.configure(background="#111b24")
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background="#111b24")
        style.configure("TLabel", background="#111b24", foreground="#e1eaf0")
        style.configure("TRadiobutton", background="#111b24", foreground="#e1eaf0")
        style.configure("TCheckbutton", background="#111b24", foreground="#e1eaf0")
        style.configure("Title.TLabel", font=("TkDefaultFont", 17, "bold"))
        style.configure("Small.TLabel", foreground="#aabcc9", font=("TkDefaultFont", 10))

        header = ttk.Frame(root, padding=(18, 14))
        header.pack(fill="x")
        ttk.Label(header, text="BRIQUES GRAPHIQUES", style="Title.TLabel").pack(anchor="w")
        ttk.Label(header, text=f"Une définition, plusieurs instances · Grille de {self.scene.grid:g} m · Placement contrôlé", style="Small.TLabel").pack(anchor="w", pady=(4, 0))
        body = ttk.Frame(root, padding=(12, 0, 12, 8))
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, width=1000, height=620, highlightthickness=0, background=self.viewport.background)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.renderer = CanvasRenderer(self.canvas)
        panel = ttk.Frame(body, padding=(18, 6), width=250)
        panel.pack(side="right", fill="y")
        tabs = ttk.Notebook(panel)
        tabs.pack(fill="x", pady=(0, 10))
        bricks_tab = ttk.Frame(tabs, padding=10)
        object_tab = ttk.Frame(tabs, padding=10)
        view_tab = ttk.Frame(tabs, padding=10)
        rules_tab = ttk.Frame(tabs, padding=10)
        interactions_tab = ttk.Frame(tabs, padding=10)
        tabs.add(bricks_tab, text="Briques")
        tabs.add(object_tab, text="Sélection")
        tabs.add(view_tab, text="Vue")
        tabs.add(rules_tab, text="Règles")
        tabs.add(interactions_tab, text="Interactions")
        ttk.Label(bricks_tab, text="Catalogue", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        self.brick = tk.StringVar(value="block")
        self.catalogue_box = ttk.Combobox(bricks_tab, textvariable=self.brick, values=self.scene.catalogue.names(), state="readonly", width=25)
        self.catalogue_box.pack(fill="x", pady=(6, 10))
        ttk.Label(bricks_tab, text="Créer une boîte en une pièce", font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        dimensions = ttk.Frame(bricks_tab)
        dimensions.pack(fill="x", pady=(6, 4))
        self.box_sizes = tuple(tk.DoubleVar(value=value) for value in (6, 3, 2))
        for axis, value in zip(("X", "Y", "Z"), self.box_sizes):
            group = ttk.Frame(dimensions)
            group.pack(side="left", fill="x", expand=True)
            ttk.Label(group, text=axis + " (m)").pack(anchor="w")
            ttk.Spinbox(group, from_=.01, to=1000, increment=.5, textvariable=value, width=6).pack(anchor="w")
        self.create_box_button = ttk.Button(bricks_tab, text="Créer la boîte et la choisir", command=self.create_box)
        self.create_box_button.pack(fill="x", pady=(4, 10))
        self.mode = tk.StringVar(value="select")
        ttk.Radiobutton(bricks_tab, text="Sélectionner / déplacer", variable=self.mode, value="select").pack(anchor="w")
        ttk.Radiobutton(bricks_tab, text="Placer au clic", variable=self.mode, value="place").pack(anchor="w")
        plane = ttk.Frame(bricks_tab)
        plane.pack(fill="x", pady=(10, 12))
        ttk.Label(plane, text="Plan Z (m)").pack(side="left")
        self.plane = tk.DoubleVar(value=0.0)
        ttk.Spinbox(plane, from_=-10, to=100, increment=.5, textvariable=self.plane, width=7).pack(side="right")
        ttk.Label(object_tab, text="Modifier la sélection", font=("TkDefaultFont", 12, "bold")).pack(anchor="w", pady=(0, 8))
        self.rotate_button = ttk.Button(object_tab, text="Tourner de 90°   [R]", command=self.rotate)
        self.rotate_button.pack(fill="x", pady=3)
        self.move_x_button = ttk.Button(object_tab, text=f"Déplacer X + {self.scene.grid:g} m   [→]", command=lambda: self.move_selected(self.scene.grid, 0))
        self.move_x_button.pack(fill="x", pady=3)
        self.delete_button = ttk.Button(object_tab, text="Retirer   [Suppr]", command=self.remove_selected)
        self.delete_button.pack(fill="x", pady=3)
        ttk.Label(object_tab, text="Dans la vue : sélectionnez puis glissez l’objet, ou utilisez les flèches pour le déplacer sur X/Y.\n\nLa rotation garde le point d’ancrage de la brique.", style="Small.TLabel", wraplength=230, justify="left").pack(anchor="w", pady=10)
        ttk.Label(view_tab, text="Vue", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        zoom_row = ttk.Frame(view_tab)
        zoom_row.pack(fill="x", pady=(6, 4))
        ttk.Button(zoom_row, text="Zoom −", command=lambda: self.zoom(.8)).pack(side="left", fill="x", expand=True)
        self.zoom_button = ttk.Button(zoom_row, text="Zoom +", command=lambda: self.zoom(1.25))
        self.zoom_button.pack(side="left", fill="x", expand=True)
        pan_row = ttk.Frame(view_tab)
        pan_row.pack(fill="x", pady=3)
        for label, dx, dy in (("←", -40, 0), ("↑", 0, -40), ("↓", 0, 40), ("→", 40, 0)):
            ttk.Button(pan_row, text=label, width=4, command=lambda x=dx, y=dy: self.pan(x, y)).pack(side="left", fill="x", expand=True)
        cut_row = ttk.Frame(view_tab)
        cut_row.pack(fill="x", pady=(8, 8))
        self.cut_enabled = tk.BooleanVar(value=False)
        self.cut_height = tk.DoubleVar(value=1.0)
        ttk.Checkbutton(cut_row, text="Coupe Z", variable=self.cut_enabled, command=self.apply_cut).pack(side="left")
        cut = ttk.Spinbox(cut_row, from_=-10, to=100, increment=.5, textvariable=self.cut_height, width=6, command=self.apply_cut)
        cut.pack(side="right")
        cut.bind("<Return>", lambda event: self.apply_cut())
        ttk.Button(view_tab, text="Vue initiale", command=self.reset_view).pack(fill="x", pady=3)
        ttk.Label(view_tab, text="Molette : zoom.\nBouton central : déplacer la vue.\nLa coupe ne modifie aucun objet.", style="Small.TLabel", wraplength=230, justify="left").pack(anchor="w", pady=12)
        self.allow_overlap = tk.BooleanVar(value=False)
        self.overlap_button = ttk.Checkbutton(rules_tab, text="Recouvrements à la pose", variable=self.allow_overlap)
        self.overlap_button.pack(anchor="w", pady=(0, 12))
        ttk.Label(rules_tab, text="Zone connue (m)\nX et Y : −8 à 24\nZ : −4 à 16", justify="left").pack(anchor="w", pady=(0, 12))
        ttk.Label(rules_tab, text="Placement et rotation : pose finale.\nDéplacement : trajet et interactions.\nUne zone inconnue reste refusée.\n\nMasquer ou couper la vue ne libère aucun emplacement.", style="Small.TLabel", wraplength=230, justify="left").pack(anchor="w")
        ttk.Label(interactions_tab, text="Pendant le déplacement", font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        self.interaction_mode = tk.StringVar(value="Bloquer")
        self._interaction_modes = {"Bloquer": "block", "Déplacer la cible": "displace", "Pénétrer": "penetrate"}
        ttk.Combobox(interactions_tab, textvariable=self.interaction_mode,
                     values=tuple(self._interaction_modes), state="readonly", width=24).pack(fill="x", pady=(5, 6))
        effort_row = ttk.Frame(interactions_tab)
        effort_row.pack(fill="x")
        ttk.Label(effort_row, text="Effort de jeu").pack(side="left")
        self.interaction_effort = tk.DoubleVar(value=1.0)
        ttk.Spinbox(effort_row, from_=0, to=1000000, increment=1, textvariable=self.interaction_effort, width=8).pack(side="right")
        ttk.Separator(interactions_tab).pack(fill="x", pady=10)
        ttk.Label(interactions_tab, text="Profil de l’objet sélectionné", font=("TkDefaultFont", 10, "bold")).pack(anchor="w")
        self.profile_can_move = tk.BooleanVar(value=True)
        ttk.Checkbutton(interactions_tab, text="Peut initier un déplacement", variable=self.profile_can_move).pack(anchor="w", pady=(4, 6))
        profile_grid = ttk.Frame(interactions_tab)
        profile_grid.pack(fill="x")
        for column, title in enumerate(("Effet", "Émet", "Accepte", "Résist.")):
            ttk.Label(profile_grid, text=title, style="Small.TLabel").grid(row=0, column=column, padx=(0, 5), sticky="w")
        self.profile_actions, self.profile_accepts, self.profile_resistances = {}, {}, {}
        for row, (name, label) in enumerate((("displace", "Déplacer"), ("replace", "Remplacer"), ("penetrate", "Pénétrer")), 1):
            self.profile_actions[name] = tk.BooleanVar(value=False)
            self.profile_accepts[name] = tk.BooleanVar(value=False)
            self.profile_resistances[name] = tk.DoubleVar(value=0.0)
            ttk.Label(profile_grid, text=label).grid(row=row, column=0, sticky="w", pady=2)
            ttk.Checkbutton(profile_grid, variable=self.profile_actions[name]).grid(row=row, column=1)
            ttk.Checkbutton(profile_grid, variable=self.profile_accepts[name]).grid(row=row, column=2)
            ttk.Spinbox(profile_grid, from_=0, to=1000000, increment=1, width=6,
                        textvariable=self.profile_resistances[name]).grid(row=row, column=3, sticky="e")
        self.apply_profile_button = ttk.Button(interactions_tab, text="Appliquer à cet objet", command=self.apply_profile)
        self.apply_profile_button.pack(fill="x", pady=(8, 4))
        ttk.Label(interactions_tab, text="Par défaut : effort ≥ résistance.\nLe remplacement se configure en Python avec des substituts explicites.",
                  style="Small.TLabel", wraplength=250, justify="left").pack(anchor="w", pady=(4, 0))
        ttk.Separator(panel).pack(fill="x", pady=8)
        ttk.Label(panel, text="Objet sélectionné", font=("TkDefaultFont", 12, "bold")).pack(anchor="w")
        self.details = tk.StringVar()
        ttk.Label(panel, textvariable=self.details, wraplength=230, justify="left").pack(anchor="w", pady=8)
        ttk.Label(panel, text="Glisser ou flèches : déplacement X/Y.\nR et Suppr : dans la zone de dessin.", style="Small.TLabel", wraplength=250, justify="left").pack(anchor="w", pady=4)
        self.status = tk.StringVar()
        ttk.Label(root, textvariable=self.status, style="Small.TLabel", padding=(18, 8)).pack(fill="x")
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", lambda event: setattr(self, "_drag_offset", None))
        self.canvas.bind("<ButtonPress-2>", self.pan_start)
        self.canvas.bind("<B2-Motion>", self.pan_drag)
        self.canvas.bind("<Configure>", self.resize)
        self.canvas.bind("<MouseWheel>", lambda event: self.zoom(1.1 if event.delta > 0 else 1 / 1.1))
        self.canvas.bind("<Button-4>", lambda event: self.zoom(1.1))
        self.canvas.bind("<Button-5>", lambda event: self.zoom(1 / 1.1))
        for key in ("r", "R"):
            self.canvas.bind("<" + key + ">", lambda event: self.rotate())
        self.canvas.bind("<Delete>", lambda event: self.remove_selected())
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.canvas.bind("<" + key + ">", lambda event, x=dx, y=dy: self.move_selected(x * self.scene.grid, y * self.scene.grid))
        self.render()

    def create_box(self):
        """Define one configurable primitive, then let the next click place it."""
        try:
            size = tuple(value.get() for value in self.box_sizes)
            index = 1
            names = set(self.scene.catalogue.names())
            while f"boite-libre-{index}" in names:
                index += 1
            name = f"boite-libre-{index}"
            brick = box_brick(name, size, color="#85b9b1")
            self.scene.catalogue.define(brick)
            self.placement.synchronize()
            self.interactions.synchronize()
        except (ValueError, self.tk.TclError) as error:
            self.status.set(f"Création refusée : {error}")
            return None
        self.catalogue_box.configure(values=self.scene.catalogue.names())
        self.brick.set(name)
        self.mode.set("place")
        self.render()
        self.status.set(f"{name} : {' × '.join(f'{value:g}' for value in size)} m, 1 volume graphique. Cliquez dans la vue pour placer cette brique.")
        return name

    def render(self):
        stats = self.renderer.update(self.scene, self.viewport, self.selected)
        self.render_count += 1
        self.status.set(f"{len(self.scene.instances())} instances · {stats.polygons} faces visibles · {stats.projected_instances} instance(s) reprojetée(s) · {stats.draw_calls} appels de dessin")
        if self.selected is None:
            self.details.set("Cliquez un objet visible, ou choisissez une brique puis « Placer au clic ».")
        else:
            item = self.scene.get(self.selected)
            measure = self.scene.measure(item.id)
            size = " × ".join(f"{number:g}" for number in measure.size)
            self.details.set(f"{item.brick}\nID : {item.id}\nDimensions : {size} m\nEmprise : {measure.cell_count} cellules\nVolume d’encombrement : {measure.bounding_volume:g} m³\n\n1 instance ; {len(self.scene.world_boxes(item.id))} volume(s) graphique(s).\nAucune masse déduite.")
        self._load_profile()
        return stats

    def _load_profile(self, *, force=False):
        if not force and self.selected == self._profile_selection:
            return
        self._profile_selection = self.selected
        self.apply_profile_button.configure(state="normal" if self.selected is not None else "disabled")
        if self.selected is None:
            return
        profile = self.interactions.profile(self.selected)
        self.profile_can_move.set(profile.can_move)
        for name in self.profile_actions:
            self.profile_actions[name].set(getattr(profile, "can_" + name))
            capability = getattr(profile, name)
            self.profile_accepts[name].set(capability.enabled)
            self.profile_resistances[name].set(capability.resistance)

    def apply_profile(self):
        if self.selected is None:
            return False
        try:
            self.interactions.synchronize()
            current = self.interactions.profile(self.selected)
            changes = {"can_move": self.profile_can_move.get()}
            for name in self.profile_actions:
                changes["can_" + name] = self.profile_actions[name].get()
                changes[name] = replace(getattr(current, name), enabled=self.profile_accepts[name].get(),
                                        resistance=self.profile_resistances[name].get())
            self.interactions.set_profile(self.selected, replace(current, **changes))
        except (ValueError, TypeError, KeyError, RuntimeError, self.tk.TclError) as error:
            self.status.set(f"Profil refusé : {error}")
            return False
        self.status.set(f"Profil appliqué à {self.selected}. Les formes et les autres objets restent inchangés.")
        return True

    def click(self, event):
        self.canvas.focus_set()
        if self.mode.get() == "place":
            try:
                z = self.plane.get()
                x, y, _ = self.viewport.ground_point(event.x, event.y, z)
                result = self.placement.place(self.brick.get(), at=(snap(x, self.scene.grid), snap(y, self.scene.grid), z), policy=self._placement_policy())
                if self._refused(result):
                    return
                item = result.instance
                self.interactions.synchronize()
            except (ValueError, TypeError, KeyError, RuntimeError, self.tk.TclError) as error:
                self.status.set(f"Placement refusé : {error}")
                return
            self.selected = item.id
            self._drag_offset = None
        else:
            self.selected = self.renderer.cache.pick(event.x, event.y)
            self._drag_offset = None
            if self.selected is not None:
                item = self.scene.get(self.selected)
                x, y, _ = self.viewport.ground_point(event.x, event.y, item.at[2])
                self._drag_offset = (item.at[0] - x, item.at[1] - y)
        self.render()

    def _placement_policy(self):
        return self._OverlapPolicy(allow_all=self.allow_overlap.get())

    def _refused(self, result):
        self.last_placement_result = result
        self.last_interaction_plan = None
        if result.accepted:
            return False
        decision = result.decision
        if decision.reason == "overlap":
            detail = "recouvrement avec " + ", ".join(decision.conflicts)
        elif decision.reason == "unknown_region":
            detail = "hors de la zone connue"
        elif decision.reason == "budget_exhausted":
            detail = "vérification incomplète : limite de calcul atteinte"
        else:
            detail = decision.reason
        self.status.set("Placement refusé : " + detail + ".")
        return True

    def _refused_interaction(self, result):
        self.last_interaction_plan = result
        self.last_placement_result = None
        if result.accepted:
            return False
        reasons = {"blocked_contact": "obstacle sur le trajet", "movement_disabled": "déplacement désactivé sur cet objet",
                   "actor_capability_disabled": "cet objet ne peut pas provoquer cet effet",
                   "target_capability_disabled": "une cible n’accepte pas cet effet",
                   "rule_rejected": "effort insuffisant ou règle non satisfaite", "secondary_contact": "obstacle sur le trajet d’une cible",
                   "initial_overlap": "recouvrement initial sans pénétration autorisée", "final_overlap": "recouvrement final non autorisé",
                   "unknown_region": "hors de la zone connue", "budget_exhausted": "vérification incomplète : limite de calcul atteinte",
                   "target_limit": "trop de cibles pour cette opération"}
        detail = reasons.get(result.reason, result.reason)
        if result.reason == "blocked_contact" and result.motion is not None:
            detail += " : " + ", ".join(contact.id for contact in result.motion.contacts)
        self.status.set("Interaction refusée : " + detail + ".")
        return True

    def _edit_selected(self, **changes):
        if self.selected is None:
            return False
        try:
            self.interactions.synchronize()
            if set(changes) == {"at"}:
                old = self.scene.get(self.selected)
                delta = tuple(new - previous for new, previous in zip(changes["at"], old.at))
                result = self.interactions.translate(self.selected, delta,
                    mode=self._interaction_modes[self.interaction_mode.get()], effort=self.interaction_effort.get())
                if self._refused_interaction(result):
                    return False
                self.render()
                return True
            result = self.placement.update(self.selected, policy=self._placement_policy(), **changes)
        except (ValueError, TypeError, KeyError, RuntimeError, self.tk.TclError) as error:
            self.status.set(f"Modification refusée : {error}")
            return False
        if self._refused(result):
            return False
        self.interactions.synchronize()
        self.render()
        return True

    def drag(self, event):
        if self.mode.get() != "select" or self.selected is None or self._drag_offset is None:
            return
        item = self.scene.get(self.selected)
        x, y, _ = self.viewport.ground_point(event.x, event.y, item.at[2])
        self._edit_selected(at=(snap(x + self._drag_offset[0], self.scene.grid),
                                snap(y + self._drag_offset[1], self.scene.grid), item.at[2]))

    def rotate(self):
        if self.selected is not None:
            item = self.scene.get(self.selected)
            self._edit_selected(turns=(item.turns + 1) % 4)

    def move_selected(self, dx, dy):
        if self.selected is not None:
            item = self.scene.get(self.selected)
            self._edit_selected(at=(item.at[0] + dx, item.at[1] + dy, item.at[2]))

    def remove_selected(self):
        if self.selected is not None:
            try:
                self.placement.remove(self.selected)
                self.interactions.synchronize()
            except (ValueError, TypeError, KeyError, RuntimeError) as error:
                self.status.set(f"Retrait refusé : {error}")
                return
            self.selected, self._drag_offset = None, None
            self.render()

    def zoom(self, factor):
        scale = max(8, min(160, self.viewport.scale * factor))
        self.viewport = replace(self.viewport, scale=scale)
        self.render()

    def pan(self, dx, dy):
        self.viewport = replace(self.viewport, origin=(self.viewport.origin[0] + dx, self.viewport.origin[1] + dy))
        self.render()

    def pan_start(self, event):
        self._pan_start = (event.x, event.y)

    def pan_drag(self, event):
        if self._pan_start is not None:
            x, y = self._pan_start
            self._pan_start = (event.x, event.y)
            self.pan(event.x - x, event.y - y)

    def resize(self, event):
        if event.width > 0 and event.height > 0 and (event.width, event.height) != (self.viewport.width, self.viewport.height):
            dx = (event.width - self.viewport.width) / 2
            self.viewport = replace(self.viewport, width=event.width, height=event.height,
                                    origin=(self.viewport.origin[0] + dx, self.viewport.origin[1]))
            self.render()

    def apply_cut(self):
        try:
            self.viewport = replace(self.viewport, cut_height=self.cut_height.get() if self.cut_enabled.get() else None)
        except (ValueError, self.tk.TclError) as error:
            self.status.set(f"Coupe refusée : {error}")
            return
        self.render()

    def reset_view(self):
        base = demo_viewport()
        self.viewport = replace(base, width=self.viewport.width, height=self.viewport.height,
                                origin=(base.origin[0] + (self.viewport.width - base.width) / 2, base.origin[1]))
        self.cut_enabled.set(False)
        self.render()


def smoke():
    """Real native interaction check; expected to run under a display/Xvfb."""
    import tkinter as tk

    root = tk.Tk()
    try:
        app = Workshop(root)
        root.update()

        def state():
            return (app.scene.instances(), app.scene.revision, app.placement.index,
                    app.scene._next_id, app.placement._next_id)

        def click_world(point):
            px, py = app.viewport.project(point)
            assert 0 < px < app.viewport.width and 0 < py < app.viewport.height
            app.canvas.event_generate("<Button-1>", x=round(px), y=round(py))
            root.update()

        def assert_refused(before, reason):
            if app.last_interaction_plan is not None:
                assert not app.last_interaction_plan.accepted
                expected = "blocked_contact" if reason == "overlap" else reason
                assert app.last_interaction_plan.reason == expected, app.last_interaction_plan.reason
            else:
                assert app.last_placement_result is not None and not app.last_placement_result.accepted
                assert app.last_placement_result.decision.reason == reason
            assert state() == before and app.placement.index is before[2]

        original_count = len(app.scene.instances())
        large = app.scene.measure("bloc-entier")
        assert large.cell_count == 72 and large.bounding_volume == 36
        assert len(app.scene.world_boxes("bloc-entier")) == 1
        app.create_box_button.invoke()
        created_brick = app.brick.get()
        definition = app.scene.catalogue.get(created_brick)
        assert created_brick.startswith("boite-libre-") and app.mode.get() == "place"
        assert len(definition.parts) == 1 and definition.parts[0].size == (6, 3, 2)
        assert len(app.scene.instances()) == original_count

        before = state()
        click_world((1, 1, 0))
        assert_refused(before, "overlap")
        assert "bloc-entier" in app.last_placement_result.decision.conflicts
        click_world((6, 5.5, 0))
        placed = app.selected
        assert placed is not None and len(app.scene.instances()) == original_count + 1
        assert app.scene.get(placed).brick == created_brick
        assert len(app.scene.world_boxes(placed)) == 1 and app.scene.measure(placed).cell_count == 72
        app.mode.set("select")
        face = next(face for face in app.renderer.cache.faces if face.instance_id == placed and face.key[-1] == "top")
        px = round(sum(point[0] for point in face.points) / len(face.points))
        py = round(sum(point[1] for point in face.points) / len(face.points))
        app.selected = None
        app.canvas.event_generate("<Button-1>", x=px, y=py)
        app.canvas.event_generate("<ButtonRelease-1>", x=px, y=py)
        root.update()
        assert app.selected == placed, (app.selected, placed)

        # A quarter turn is a checked placement, not an unconditional edit.
        blocker = app.placement.place("block", at=(4, 8, 0), id="smoke-blocker")
        assert blocker.accepted
        app.render()
        before = state()
        app.rotate_button.invoke()
        root.update()
        assert_refused(before, "overlap")
        assert "smoke-blocker" in app.last_placement_result.decision.conflicts
        app.placement.remove("smoke-blocker")
        old = app.scene.get(placed)
        app.rotate_button.invoke()
        root.update()
        assert app.scene.get(placed).turns == (old.turns + 1) % 4
        before = state()
        app.move_selected(-4, -5.5)
        root.update()
        assert_refused(before, "overlap")
        app.move_x_button.invoke()
        root.update()
        assert app.scene.get(placed).at[0] == old.at[0] + app.scene.grid

        # Opting into overlap never turns an unknown area into a known one.
        app.overlap_button.invoke()
        before = state()
        app.move_selected(100, 0)
        root.update()
        assert_refused(before, "unknown_region")
        app.mode.set("place")
        app.brick.set("block")
        click_world((1, 1, 0))
        overlap_id = app.selected
        assert overlap_id != placed and app.last_placement_result.accepted
        app.delete_button.invoke()
        assert all(item.id != overlap_id for item in app.scene.instances())
        app.overlap_button.invoke()
        assert not app.allow_overlap.get()
        app.selected = placed
        app.mode.set("select")
        app.render()

        before_view = state()
        app.zoom_button.invoke()
        app.pan(5, 3)
        app.cut_enabled.set(True)
        app.cut_height.set(.5)
        app.apply_cut()
        root.update()
        assert state() == before_view and app.placement.index is before_view[2]
        freed = app.placement.index.get(placed)
        app.delete_button.invoke()
        root.update()
        assert len(app.scene.instances()) == original_count and all(item.id != placed for item in app.scene.instances())
        assert app.placement.index.check(freed).allowed
        items = app.canvas.find_all()
        stable = app.renderer.update(app.scene, app.viewport, app.selected)
        assert stable.projected_instances == stable.draw_calls == 0
        assert app.canvas.find_all() == items
        renders = app.render_count
        root.after(30, root.quit)
        root.mainloop()
        assert app.render_count == renders, "The idle window must not have a redraw loop"
        interaction_proof = _interaction_smoke(root)
        return {"status": "ok", "native_window": True, "box_creation": True, "placement": True, "polygon_selection": True,
                "rotation": True, "movement": True, "removal": True, "camera_does_not_mutate_scene": True,
                "overlap_rejected_atomically": True, "blocked_rotation_preserves_state": True,
                "blocked_move_preserves_state": True, "unknown_rejected_even_with_overlap": True,
                "overlap_policy_controlled": True, "removal_releases_occupation": True,
                "unchanged_draw_calls": 0, "unchanged_projected_instances": 0,
                "large_object_instances": 1, "large_object_boxes": 1, "large_object_footprint_cells": 72,
                **interaction_proof}
    finally:
        root.destroy()


def _interaction_smoke(parent):
    """Exercise the new per-object controls in a separate small native scene."""
    import tkinter as tk

    window = tk.Toplevel(parent)
    try:
        scene = Scene()
        scene.place("block", id="actor")
        scene.place("block", at=(1, 0, 0), id="target")
        app = Workshop(window, scene)
        window.update()

        def state():
            return (scene.instances(), scene.revision, app.placement.index, app.interactions.world)

        app.selected = "actor"
        app.render()
        app.profile_actions["displace"].set(True)
        app.profile_actions["penetrate"].set(True)
        app.apply_profile_button.invoke()
        assert app.interactions.profile("actor").can_displace
        app.selected = "target"
        app.render()
        for name in ("displace", "penetrate"):
            app.profile_accepts[name].set(True)
            app.profile_resistances[name].set(2)
        app.apply_profile_button.invoke()
        assert app.interactions.profile("target").displace.resistance == 2
        app.selected = "actor"
        app.render()
        app.interaction_mode.set("Déplacer la cible")
        app.interaction_effort.set(1)
        before = state()
        app.move_selected(1, 0)
        window.update()
        assert not app.last_interaction_plan.accepted and app.last_interaction_plan.reason == "rule_rejected"
        assert state() == before
        app.interaction_effort.set(2)
        app.move_selected(1, 0)
        window.update()
        assert app.last_interaction_plan.accepted
        assert scene.get("actor").at == (1, 0, 0) and scene.get("target").at == (2, 0, 0)
        app.interaction_mode.set("Pénétrer")
        app.move_selected(1, 0)
        window.update()
        assert app.last_interaction_plan.accepted
        assert scene.get("actor").at == scene.get("target").at == (2, 0, 0)
        assert {item.id for item in scene.instances()} == {"actor", "target"}
        app.profile_can_move.set(False)
        app.apply_profile_button.invoke()
        before = state()
        app.move_selected(0, 1)
        window.update()
        assert not app.last_interaction_plan.accepted and app.last_interaction_plan.reason == "movement_disabled"
        assert state() == before
        app.zoom(1.1)
        app.pan(5, 3)
        app.cut_enabled.set(True)
        app.apply_cut()
        window.update()
        assert state() == before
        return {"interaction_profiles_edited": True, "interaction_threshold_refused": True,
                "coordinated_displacement": True, "penetration_preserves_objects": True,
                "disabled_movement_refused": True, "interaction_camera_neutral": True}
    finally:
        window.destroy()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Atelier natif de briques graphiques sur CPU")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--svg", type=Path, help="Exporter la vue sans ouvrir de fenêtre")
    modes.add_argument("--smoke", action="store_true", help="Exercer la fenêtre native puis terminer (CI avec affichage)")
    args = parser.parse_args(argv)
    if args.svg is not None:
        cache = RenderCache()
        result = cache.update(demo_scene(), demo_viewport())
        args.svg.parent.mkdir(parents=True, exist_ok=True)
        args.svg.write_text(cache.to_svg(selected="bloc-entier"), encoding="utf-8")
        print(json.dumps({"svg": str(args.svg), "instances": result.projected_instances, "polygons": result.polygons}))
        return 0
    try:
        import tkinter as tk
        if args.smoke:
            print(json.dumps(smoke(), ensure_ascii=False))
        else:
            root = tk.Tk()
            Workshop(root)
            root.mainloop()
    except ImportError as error:
        print(f"Interface native indisponible : {error}. Installer Tkinter/Tcl-Tk pour votre Python ; --svg reste utilisable sans fenêtre.", file=sys.stderr)
        return 2
    except tk.TclError as error:
        print(f"Affichage natif indisponible : {error}. Le mode --svg fonctionne sans affichage.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
