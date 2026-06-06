import psutil
import time
import threading
from datetime import datetime
from database.db_manager import DBManager


class BandwidthMonitor:
    """
    Surveille la consommation de bande passante
    de chaque interface réseau de la machine.
    """

    def __init__(self, db_manager: DBManager, interval: int = 60):
        """
        Initialise le moniteur de bande passante.
        
        :param db_manager: gestionnaire de base de données
        :param interval: intervalle de mesure en secondes (défaut 60s)
        """
        self.db = db_manager
        self.interval = interval
        self._running = False
        self._thread = None
        self._last_counters = {}

    # ─────────────────────────────────────────
    # DÉMARRAGE / ARRÊT
    # ─────────────────────────────────────────

    def start(self):
        """Démarre la surveillance en arrière-plan."""
        if self._running:
            return
        self._running = True
        self._last_counters = self._get_current_counters()
        self._thread = threading.Thread(
            target=self._run_loop,
            daemon=True,
            name="BandwidthMonitor"
        )
        self._thread.start()
        print("[BandwidthMonitor] Surveillance démarrée.")

    def stop(self):
        """Arrête la surveillance."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
        print("[BandwidthMonitor] Surveillance arrêtée.")

    # ─────────────────────────────────────────
    # BOUCLE PRINCIPALE
    # ─────────────────────────────────────────

    def _run_loop(self):
        """Boucle qui mesure la bande passante à intervalles réguliers."""
        while self._running:
            time.sleep(self.interval)
            if self._running:
                self._measure_and_save()

    # ─────────────────────────────────────────
    # MESURE
    # ─────────────────────────────────────────

    def _get_current_counters(self) -> dict:
        """Récupère les compteurs réseau actuels par interface."""
        counters = {}
        stats = psutil.net_io_counters(pernic=True)
        for interface, data in stats.items():
            counters[interface] = {
                "bytes_in":    data.bytes_recv,
                "bytes_out":   data.bytes_sent,
                "packets_in":  data.packets_recv,
                "packets_out": data.packets_sent,
            }
        return counters

    def _measure_and_save(self):
        """
        Calcule la différence depuis la dernière mesure
        et sauvegarde en base de données.
        """
        current = self._get_current_counters()
        timestamp = datetime.now()

        for interface, data in current.items():
            previous = self._last_counters.get(interface)
            if previous is None:
                continue

            bytes_in    = data["bytes_in"]    - previous["bytes_in"]
            bytes_out   = data["bytes_out"]   - previous["bytes_out"]
            packets_in  = data["packets_in"]  - previous["packets_in"]
            packets_out = data["packets_out"] - previous["packets_out"]

            # On ignore les interfaces sans activité
            if bytes_in == 0 and bytes_out == 0:
                continue

            # Sauvegarde en base
            self.db.execute(
                """
                INSERT INTO bandwidth_usage
                    (host_id, bytes_in, bytes_out, packets_in, packets_out,
                     interface, timestamp)
                VALUES (NULL, ?, ?, ?, ?, ?, ?)
                """,
                (bytes_in, bytes_out, packets_in, packets_out,
                 interface, timestamp.strftime("%Y-%m-%d %H:%M:%S"))
            )

            # Vérification du seuil d'alerte
            self._check_threshold(interface, bytes_in, bytes_out, timestamp)

        # Mise à jour des derniers compteurs
        self._last_counters = current
        print(f"[BandwidthMonitor] Mesure effectuée à {timestamp.strftime('%H:%M:%S')}")

    # ─────────────────────────────────────────
    # ALERTES
    # ─────────────────────────────────────────

    def _check_threshold(
        self,
        interface: str,
        bytes_in: int,
        bytes_out: int,
        timestamp: datetime,
        threshold_mb: float = 100.0
    ):
        """
        Crée une alerte si la consommation dépasse le seuil.
        
        :param threshold_mb: seuil en mégaoctets (défaut 100 Mo par mesure)
        """
        total_mb = (bytes_in + bytes_out) / (1024 * 1024)
        if total_mb >= threshold_mb:
            message = (
                f"Bande passante élevée sur {interface} : "
                f"{total_mb:.1f} Mo en {self.interval}s"
            )
            self.db.execute(
                """
                INSERT INTO alerts
                    (host_id, type, severity, message, details,
                     created_at, is_resolved)
                VALUES (NULL, 'bandwidth_exceeded', 'warning', ?, ?, ?, 0)
                """,
                (
                    message,
                    f'{{"interface": "{interface}", "total_mb": {total_mb:.2f}}}',
                    timestamp.strftime("%Y-%m-%d %H:%M:%S")
                )
            )
            print(f"[BandwidthMonitor] ⚠️  Alerte : {message}")

    # ─────────────────────────────────────────
    # CONSULTATION DES DONNÉES
    # ─────────────────────────────────────────

    def get_recent_usage(self, limit: int = 50) -> list:
        """
        Retourne les dernières mesures de bande passante.
        
        :param limit: nombre de lignes à retourner
        :return: liste de dictionnaires
        """
        rows = self.db.fetch_all(
            """
            SELECT interface, bytes_in, bytes_out,
                   packets_in, packets_out, timestamp
            FROM bandwidth_usage
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (limit,)
        )
        return rows

    def get_total_usage_by_interface(self) -> list:
        """
        Retourne la consommation totale groupée par interface.
        
        :return: liste de dictionnaires
        """
        rows = self.db.fetch_all(
            """
            SELECT interface,
                   SUM(bytes_in)    AS total_bytes_in,
                   SUM(bytes_out)   AS total_bytes_out,
                   COUNT(*)         AS nb_mesures
            FROM bandwidth_usage
            GROUP BY interface
            ORDER BY total_bytes_in DESC
            """
        )
        return rows