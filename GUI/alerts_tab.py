from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidget,
    QTableWidgetItem, QLabel, QPushButton, QComboBox,
    QHeaderView, QMessageBox, QFrame
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QFont
from database.db_manager import DBManager


class AlertsTab(QWidget):
    """
    Onglet affichant toutes les alertes du réseau.
    Permet de filtrer, consulter et résoudre les alertes.
    """

    # Couleurs par sévérité
    SEVERITY_COLORS = {
        "info":      "#2ecc71",   # vert
        "warning":   "#f39c12",   # orange
        "critical":  "#e74c3c",   # rouge
        "emergency": "#2c3e50",   # noir
    }

    def __init__(self, db_manager: DBManager, parent=None):
        super().__init__(parent)
        self.db = db_manager
        self._setup_ui()
        self._start_auto_refresh()

    # ─────────────────────────────────────────
    # CONSTRUCTION DE L'INTERFACE
    # ─────────────────────────────────────────

    def _setup_ui(self):
        """Construit tous les éléments visuels de l'onglet."""
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(15, 15, 15, 15)

        # Titre
        title = QLabel("🚨 Centre d'alertes")
        title.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        layout.addWidget(title)

        # Barre de compteur
        self.counter_label = QLabel("Chargement...")
        self.counter_label.setFont(QFont("Segoe UI", 10))
        layout.addWidget(self.counter_label)

        # Séparateur
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(separator)

        # Barre de filtres + boutons
        layout.addLayout(self._build_toolbar())

        # Table des alertes
        self.table = self._build_table()
        layout.addWidget(self.table)

    def _build_toolbar(self) -> QHBoxLayout:
        """Construit la barre de filtres et boutons."""
        bar = QHBoxLayout()

        # Filtre par sévérité
        bar.addWidget(QLabel("Filtrer :"))
        self.filter_combo = QComboBox()
        self.filter_combo.addItems([
            "Toutes",
            "Non résolues",
            "Critiques",
            "Info",
            "Warning",
            "Emergency"
        ])
        self.filter_combo.currentTextChanged.connect(self._load_alerts)
        bar.addWidget(self.filter_combo)

        bar.addStretch()

        # Bouton résoudre
        self.btn_resolve = QPushButton("✅ Marquer comme résolue")
        self.btn_resolve.clicked.connect(self._resolve_selected)
        self.btn_resolve.setStyleSheet(
            "background-color: #27ae60; color: white; "
            "padding: 6px 14px; border-radius: 4px;"
        )
        bar.addWidget(self.btn_resolve)

        # Bouton actualiser
        btn_refresh = QPushButton("🔄 Actualiser")
        btn_refresh.clicked.connect(self._load_alerts)
        btn_refresh.setStyleSheet(
            "background-color: #2980b9; color: white; "
            "padding: 6px 14px; border-radius: 4px;"
        )
        bar.addWidget(btn_refresh)

        return bar

    def _build_table(self) -> QTableWidget:
        """Construit le tableau des alertes."""
        columns = ["ID", "Type", "Sévérité", "Message", "Hôte", "Date", "Résolue"]
        table = QTableWidget(0, len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        return table

    # ─────────────────────────────────────────
    # CHARGEMENT DES DONNÉES
    # ─────────────────────────────────────────

    def _load_alerts(self):
        """Charge les alertes selon le filtre sélectionné."""
        filtre = self.filter_combo.currentText()

        if filtre == "Toutes":
            query = """
                SELECT a.id, a.type, a.severity, a.message,
                       COALESCE(h.name_custom, h.ip_address, 'N/A') AS hote,
                       a.created_at, a.is_resolved
                FROM alerts a
                LEFT JOIN hosts h ON a.host_id = h.id
                ORDER BY a.created_at DESC
            """
            params = ()

        elif filtre == "Non résolues":
            query = """
                SELECT a.id, a.type, a.severity, a.message,
                       COALESCE(h.name_custom, h.ip_address, 'N/A') AS hote,
                       a.created_at, a.is_resolved
                FROM alerts a
                LEFT JOIN hosts h ON a.host_id = h.id
                WHERE a.is_resolved = 0
                ORDER BY a.created_at DESC
            """
            params = ()

        else:
            # Filtre par sévérité
            severity_map = {
                "Critiques":  "critical",
                "Info":       "info",
                "Warning":    "warning",
                "Emergency":  "emergency",
            }
            severity = severity_map.get(filtre, "info")
            query = """
                SELECT a.id, a.type, a.severity, a.message,
                       COALESCE(h.name_custom, h.ip_address, 'N/A') AS hote,
                       a.created_at, a.is_resolved
                FROM alerts a
                LEFT JOIN hosts h ON a.host_id = h.id
                WHERE a.severity = ?
                ORDER BY a.created_at DESC
            """
            params = (severity,)

        rows = self.db.fetch_all(query, params) if params else \
               self.db.fetch_all(query)

        self._fill_table(rows)
        self._update_counter()

    def _fill_table(self, rows: list):
        """Remplit le tableau avec les données."""
        self.table.setRowCount(0)

        for row_data in rows:
            row_idx = self.table.rowCount()
            self.table.insertRow(row_idx)

            values = [
                str(row_data["id"]),
                row_data["type"],
                row_data["severity"],
                row_data["message"],
                row_data["hote"],
                row_data["created_at"],
                "Oui" if row_data["is_resolved"] else "Non",
            ]

            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                # Colorier selon la sévérité
                severity = row_data["severity"]
                color = self.SEVERITY_COLORS.get(severity, "#ffffff")
                if col == 2:  # colonne Sévérité
                    item.setBackground(QColor(color))
                    item.setForeground(QColor("#ffffff"))

                self.table.setItem(row_idx, col, item)

    def _update_counter(self):
        """Met à jour le compteur d'alertes non résolues."""
        result = self.db.fetch_one(
            "SELECT COUNT(*) AS total FROM alerts WHERE is_resolved = 0"
        )
        total = result["total"] if result else 0
        self.counter_label.setText(
            f"🔴 {total} alerte(s) non résolue(s) en attente"
        )

    # ─────────────────────────────────────────
    # ACTIONS
    # ─────────────────────────────────────────

    def _resolve_selected(self):
        """Marque l'alerte sélectionnée comme résolue."""
        selected = self.table.selectedItems()
        if not selected:
            QMessageBox.warning(
                self,
                "Aucune sélection",
                "Veuillez sélectionner une alerte à résoudre."
            )
            return

        row = self.table.currentRow()
        alert_id = int(self.table.item(row, 0).text())
        is_resolved = self.table.item(row, 6).text()

        if is_resolved == "Oui":
            QMessageBox.information(
                self,
                "Déjà résolue",
                "Cette alerte est déjà marquée comme résolue."
            )
            return

        timestamp = __import__("datetime").datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        self.db.execute(
            """
            UPDATE alerts
            SET is_resolved = 1,
                resolved_at = ?,
                resolved_by = 'Mayemeti'
            WHERE id = ?
            """,
            (timestamp, alert_id)
        )

        QMessageBox.information(
            self,
            "Succès",
            f"Alerte #{alert_id} marquée comme résolue ✅"
        )
        self._load_alerts()

    # ─────────────────────────────────────────
    # RAFRAÎCHISSEMENT AUTOMATIQUE
    # ─────────────────────────────────────────

    def _start_auto_refresh(self):
        """Rafraîchit automatiquement toutes les 5 secondes."""
        self._load_alerts()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._load_alerts)
        self.timer.start(5000)