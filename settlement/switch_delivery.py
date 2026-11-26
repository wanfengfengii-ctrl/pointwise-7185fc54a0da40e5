from http.client import HTTPException
from urllib.parse import quote

from relay_core import ApiError, json_request


class SwitchBasisDeliverer:
    """启用前经 HTTP 核实新版各岗已持久取得执行新版所需的依据。"""

    def __init__(self, peers):
        self.peers = dict(peers)

    def verify_bases(self, round_id, route_id, stations):
        for station in stations:
            endpoint = self.peers.get(station)
            if endpoint is None:
                return False, tuple(stations)
            try:
                status, payload = json_request(
                    endpoint, 'GET', '/switch-bases/' + quote(f'{round_id}/{route_id}', safe='/'))
            except (OSError, HTTPException, ApiError, ValueError, RecursionError):
                return False, tuple(stations)
            if status != 200 or not isinstance(payload, dict):
                return False, tuple(stations)
        return True, tuple(stations)

    def deliver(self, round_id, view, route_record, stations):
        """向新版各岗推送依据；任一岗不可达或回报失答即返回失败，调用方保持待启用。"""
        for station in stations:
            endpoint = self.peers.get(station)
            if endpoint is None:
                return False, tuple(stations)
            body = {'station': station, 'basis': {
                'round_id': round_id, 'view': view, 'route': route_record}}
            try:
                status, payload = json_request(endpoint, 'POST', '/switch-bases', body)
            except (OSError, HTTPException, ApiError, ValueError, RecursionError):
                return False, tuple(stations)
            if status != 200:
                return False, tuple(stations)
        return True, tuple(stations)
