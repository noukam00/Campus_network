import threading
import time
from datetime import datetime
from ping3 import ping
from database.db_manager import DBManager


class PingMonitor:
    """
    Ping automatique de tous les hôtes actifs.
    Détecte les déconnexions et crée des alertes.
    """

    def __init__(self, db_manager: DBManager, interval: int = 60):
        """
        Initialise le moniteur de ping.

        :param db_manager: gestionnaire de base de données
        :param interval: intervalle de ping en secondes (défaut 60s)
        """
        self.db = db_manager
        self.interval = interval
        self._running = False
        self._thread = None

    # ─────────────────────────────────────────
    # DÉMARRAGE / ARRÊT
    # ─────────────────────────────────────────

    def start(self):
        """Démarre le ping en arrière-plan."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop,
            daemon=True,
            name="PingMonitor"
        )
        self._thread.start()
        print("[PingMonitor] Surveillance démarrée.")

    def stop(self):
        """Arrête le ping."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=5)
        print("[PingMonitor] Surveillance arrêtée.")

    # ─────────────────────────────────────────
    # BOUCLE PRINCIPALE
    # ─────────────────────────────────────────

    def _run_loop(self):
        """Boucle qui ping tous les hôtes à intervalles réguliers."""
        while self._running:
            self._ping_all_hosts()
            time.sleep(self.interval)

    # ─────────────────────────────────────────
    # PING DES HÔTES
    # ─────────────────────────────────────────

    def _ping_all_hosts(self):
        """Récupère tous les hôtes actifs et les ping un par un."""
        hosts = self.db.fetch_all(
            """
            SELECT id, ip_address, hostname, name_custom
            FROM hosts
            WHERE is_active = 1 AND is_blocked = 0
            """
        )

        if not hosts:
            print("[PingMonitor] Aucun hôte actif trouvé.")
            return

        print(f"[PingMonitor] Ping de {len(hosts)} hôte(s)...")

        for host in hosts:
            self._ping_host(host)

    def _ping_host(self, host: dict):
        """
        Ping un hôte et met à jour son statut.

        :param host: dictionnaire contenant les infos de l'hôte
        """
        host_id    = host["id"]
        ip_address = host["ip_address"]
        nom        = host.get("name_custom") or host.get("hostname") or ip_address
        timestamp  = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            response = ping(ip_address, timeout=2)
        except Exception:
            response = None

        if response is not None and response is not False:
            # Hôte répond → actif
            self.db.execute(
                """
                UPDATE hosts
                SET is_active = 1, last_seen = ?
                WHERE id = ?
                """,
                (timestamp, host_id)
            )
            print(f"[PingMonitor] ✅ {nom} ({ip_address}) — en ligne")
        else:
            # Hôte ne répond pas → hors ligne + alerte
            self.db.execute(
                """
                UPDATE hosts
                SET is_active = 0
                WHERE id = ?
                """,
                (host_id,)
            )
            self._create_alert(host_id, ip_address, nom, timestamp)
            print(f"[PingMonitor] ❌ {nom} ({ip_address}) — hors ligne")

    # ─────────────────────────────────────────
    # ALERTES
    # ─────────────────────────────────────────

    def _create_alert(
        self,
        host_id: int,
        ip_address: str,
        nom: str,
        timestamp: str
    ):
        """
        Crée une alerte si l'hôte ne répond plus au ping.
        Évite les doublons si une alerte non résolue existe déjà.
        """
        # Vérifier si une alerte active existe déjà pour cet hôte
        existing = self.db.fetch_one(
            """
            SELECT id FROM alerts
            WHERE host_id = ?
              AND type = 'ping_timeout'
              AND is_resolved = 0
            """,
            (host_id,)
        )

        if existing:
            # Alerte déjà ouverte, pas de doublon
            return

        message = f"L'équipement {nom} ({ip_address}) ne répond plus au ping."
        self.db.execute(
            """
            INSERT INTO alerts
                (host_id, type, severity, message, details,
                 created_at, is_resolved)
            VALUES (?, 'ping_timeout', 'critical', ?, ?, ?, 0)
            """,
            (
                host_id,
                message,
                f'{{"ip": "{ip_address}", "nom": "{nom}"}}',
                timestamp
            )
        )
        print(f"[PingMonitor] 🚨 Alerte créée pour {nom} ({ip_address})")

    # ─────────────────────────────────────────
    # CONSULTATION DES DONNÉES
    # ─────────────────────────────────────────

    def get_active_hosts(self) -> list:
        """Retourne la liste des hôtes actifs."""
        return self.db.fetch_all(
            """
            SELECT id, ip_address, hostname, name_custom, last_seen
            FROM hosts
            WHERE is_active = 1
            ORDER BY last_seen DESC
            """
        )

    def get_offline_hosts(self) -> list:
        """Retourne la liste des hôtes hors ligne."""
        return self.db.fetch_all(
            """
            SELECT id, ip_address, hostname, name_custom, last_seen
            FROM hosts
            WHERE is_active = 0
            ORDER BY last_seen DESC
            """
        )

    def get_ping_alerts(self) -> list:
        """Retourne toutes les alertes de ping non résolues."""
        return self.db.fetch_all(
            """
            SELECT a.id, a.message, a.created_at,
                   h.ip_address, h.name_custom
            FROM alerts a
            LEFT JOIN hosts h ON a.host_id = h.id
            WHERE a.type = 'ping_timeout'
              AND a.is_resolved = 0
            ORDER BY a.created_at DESC
            """
        )