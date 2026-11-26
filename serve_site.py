import argparse
from contextlib import ExitStack
from pathlib import Path
import secrets
import signal
from threading import Thread

from settlement.office_http import serve_office
from stations.http_service import serve_station


def site_key(directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "site.key"
    try:
        with path.open("xb") as stream:
            stream.write(secrets.token_hex(32).encode("ascii"))
    except FileExistsError:
        pass
    return path.read_bytes()


def stop_station(server, listener):
    server.shutdown()
    listener.join()


def run_site(directory, port):
    key = site_key(directory)
    with ExitStack() as services:
        peers = {}
        for station in ("A", "B", "C", "D"):
            server = services.enter_context(serve_station(directory / station, station, key=key))
            listener = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
            listener.start()
            services.callback(stop_station, server, listener)
            peers[station] = f"http://127.0.0.1:{server.server_port}"
        office = services.enter_context(serve_office(directory / "office", peers, key=key,
                                                     port=port, sample=True))
        print(f"http://127.0.0.1:{office.server_port}", flush=True)
        office.serve_forever(poll_interval=0.1)


def terminate(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description="启动样例现场的舞监和四个工位")
    parser.add_argument("--host", choices=["127.0.0.1"], default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--directory", type=Path, default=Path("local/site-api"))
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, terminate)
    try:
        run_site(args.directory, args.port)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
