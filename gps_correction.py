"""Correção local de posições GPS imprecisas por interpolação de trajetória.

Este módulo não consulta serviços externos nem faz encaixe em segmentos do
OpenStreetMap. Ele substitui uma fixação de baixa confiança pela interpolação
entre duas fixações confiáveis que a envolvem no tempo, quando a distância e o
intervalo entre as âncoras são compatíveis.
"""

import math


class LocalTrajectoryCorrector:
    """Resolve posições de baixa precisão usando âncoras GPS próximas no tempo."""

    def __init__(
        self,
        anchor_accuracy_m=10.0,
        max_anchor_gap_s=6.0,
        max_anchor_distance_m=100.0,
        max_pending_age_s=10.0,
    ):
        self.anchor_accuracy_m = float(anchor_accuracy_m)
        self.max_anchor_gap_s = float(max_anchor_gap_s)
        self.max_anchor_distance_m = float(max_anchor_distance_m)
        self.max_pending_age_s = float(max_pending_age_s)
        self.last_good_anchor = None
        self.pending = []

    @staticmethod
    def distance_m(lat1, lon1, lat2, lon2):
        radius = 6371000.0
        p1 = math.radians(float(lat1))
        p2 = math.radians(float(lat2))
        dp = math.radians(float(lat2) - float(lat1))
        dl = math.radians(float(lon2) - float(lon1))
        a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
        return 2.0 * radius * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))

    @staticmethod
    def _original(fix, method="gps_original_baixa_confianca", confidence="baixa"):
        result = dict(fix)
        result.update({
            "adjusted_lat": float(fix["lat"]),
            "adjusted_lon": float(fix["lon"]),
            "adjustment_method": method,
            "adjustment_confidence": confidence,
        })
        return result

    def _resolve_between_anchors(self, current_anchor):
        previous = self.last_good_anchor
        if previous is None:
            return [], list(self.pending)

        previous_ts = float(previous["timestamp"])
        current_ts = float(current_anchor["timestamp"])
        gap = current_ts - previous_ts
        anchor_distance = self.distance_m(
            previous["lat"], previous["lon"],
            current_anchor["lat"], current_anchor["lon"],
        )
        can_interpolate = (
            0.0 < gap <= self.max_anchor_gap_s
            and anchor_distance <= self.max_anchor_distance_m
        )

        resolved = []
        remaining = []
        for fix in sorted(self.pending, key=lambda item: float(item["timestamp"])):
            fix_ts = float(fix["timestamp"])
            if fix_ts < previous_ts:
                resolved.append(self._original(fix, "gps_original_sem_ancora_anterior", "baixa"))
            elif fix_ts <= current_ts:
                if can_interpolate and gap > 0.0:
                    fraction = max(0.0, min(1.0, (fix_ts - previous_ts) / gap))
                    adjusted_lat = float(previous["lat"]) + fraction * (
                        float(current_anchor["lat"]) - float(previous["lat"])
                    )
                    adjusted_lon = float(previous["lon"]) + fraction * (
                        float(current_anchor["lon"]) - float(previous["lon"])
                    )
                    result = dict(fix)
                    result.update({
                        "adjusted_lat": adjusted_lat,
                        "adjusted_lon": adjusted_lon,
                        "adjustment_method": "interpolacao_entre_fixes_confiaveis",
                        "adjustment_confidence": "estimada",
                        "anchor_gap_s": gap,
                        "anchor_distance_m": anchor_distance,
                    })
                    resolved.append(result)
                else:
                    resolved.append(self._original(
                        fix, "gps_original_intervalo_incompativel", "baixa"
                    ))
            else:
                remaining.append(fix)

        self.pending = remaining
        return resolved, remaining

    def add_fix(self, fix):
        """Adiciona uma fixação e retorna as posições que já podem ser resolvidas."""
        item = dict(fix)
        item["timestamp"] = float(item["timestamp"])
        item["lat"] = float(item["lat"])
        item["lon"] = float(item["lon"])
        try:
            accuracy = float(item.get("accuracy"))
        except (TypeError, ValueError):
            accuracy = None
        item["accuracy"] = accuracy

        is_anchor = accuracy is not None and 0.0 < accuracy <= self.anchor_accuracy_m
        if is_anchor:
            resolved, _ = self._resolve_between_anchors(item)
            resolved.append(self._original(item, "gps_original_ancora_confiavel", "alta"))
            # Não retrocede a âncora quando o Android entrega uma posição fora de ordem.
            if self.last_good_anchor is None or item["timestamp"] > float(self.last_good_anchor["timestamp"]):
                self.last_good_anchor = item
            return sorted(resolved, key=lambda value: float(value["timestamp"]))

        if self.last_good_anchor is not None and item["timestamp"] <= float(self.last_good_anchor["timestamp"]):
            return [self._original(item, "gps_original_fora_de_ordem", "baixa")]

        self.pending.append(item)
        cutoff = item["timestamp"] - self.max_pending_age_s
        expired = [p for p in self.pending if float(p["timestamp"]) <= cutoff]
        self.pending = [p for p in self.pending if float(p["timestamp"]) > cutoff]
        return [self._original(p, "gps_original_sem_ancora_proxima", "baixa") for p in sorted(expired, key=lambda value: float(value["timestamp"]))]

    def finalize(self):
        """Libera posições ainda pendentes sem descartá-las ao encerrar a coleta."""
        resolved = [
            self._original(p, "gps_original_sem_ancora_final", "baixa")
            for p in sorted(self.pending, key=lambda value: float(value["timestamp"]))
        ]
        self.pending = []
        self.last_good_anchor = None
        return resolved

    def reset(self):
        self.pending = []
        self.last_good_anchor = None
