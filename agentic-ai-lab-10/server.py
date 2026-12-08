"""Lab 10 server (given, do not edit). Standard library only.

    python server.py                      uses squad_agents.py (your file)
    python server.py --agents NAME        uses NAME.py

Then open http://localhost:8010/?team=solo in a browser and press Start.

The server plays the part of the radio: each agent gets only its OWN observation and
the messages sent to it. Messages arrive one tick later and can be lost (?loss=0.3).
"""
import argparse
import base64
import importlib
import json
import random
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent


class Squad:
    def __init__(self, module):
        self.module = module
        self.agents, self.inbox, self.stats = {}, {}, {}
        self.team, self.loss, self.seed = "solo", 0.0, 0

    def reset(self, team, seed, loss):
        if team not in self.module.TEAMS:
            raise ValueError(f"unknown team '{team}'. Available: {', '.join(self.module.TEAMS)}")
        self.team, self.seed, self.loss = team, seed, loss
        self.radio = random.Random(seed * 7919 + 1)
        ids = ["a", "b", "c"]
        self.agents = {i: self.module.TEAMS[team](i, ids, random.Random(seed * 31 + n))
                       for n, i in enumerate(ids)}
        self.inbox = {i: [] for i in ids}

    def step(self, tick, observations):
        actions, outgoing = {}, []
        for obs in observations:
            me = obs["id"]
            action = self.agents[me].step(tick, obs, self.inbox[me]) or {}
            for msg in action.pop("send", []):
                outgoing.append((me, msg))
            actions[me] = action
        self.inbox = {i: [] for i in self.agents}
        for sender, msg in outgoing:
            self.stats["messages"] = self.stats.get("messages", 0) + 1
            for other in self.agents:
                if other == sender:
                    continue
                if self.radio.random() < self.loss:
                    self.stats["lost"] = self.stats.get("lost", 0) + 1
                else:
                    self.inbox[other].append(dict(msg, sender=sender))
        return actions

    def summary(self, data):
        rows = data["rows"]
        n = len(rows)
        wins = sum(r["result"] == "win" for r in rows)
        losses = sum(r["result"] == "loss" for r in rows)
        text = (f"team={data['team']} loss={data['loss']} matches={n} | wins {wins} ({wins / n:.0%}) "
                f"losses {losses} draws {n - wins - losses} | avg blue alive {sum(r['blue_alive'] for r in rows) / n:.2f} "
                f"| avg ticks {sum(r['ticks'] for r in rows) / n:.0f} | messages per match {self.stats.get('messages', 0) / n:.0f}")
        print(text, flush=True)
        with open(HERE / "results.txt", "a", encoding="utf-8") as f:
            f.write(text + "\n")
        self.stats = {}
        return {"text": text}


class Handler(BaseHTTPRequestHandler):
    squad = None

    def _send(self, code, body, kind="application/json"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/arena.html"):
            self._send(200, (HERE / "arena.html").read_text(encoding="utf-8"), "text/html")
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            if self.path == "/reset":
                if data.get("first"):
                    self.squad.stats = {}                  # a new batch starts counting from zero
                self.squad.reset(data["team"], int(data["seed"]), float(data["loss"]))
                reply = {"ok": True}
            elif self.path == "/step":
                reply = {"actions": self.squad.step(data["tick"], data["agents"])}
            elif self.path == "/shot":                 # save a picture of the arena
                folder = HERE / "screenshots"
                folder.mkdir(exist_ok=True)
                name = "".join(c for c in data["name"] if c.isalnum() or c in "-_")
                (folder / (name + ".png")).write_bytes(base64.b64decode(data["png"].split(",")[1]))
                reply = {"ok": True}
            elif self.path == "/result":
                reply = self.squad.summary(data)
            else:
                return self._send(404, "not found", "text/plain")
            self._send(200, json.dumps(reply))
        except Exception as err:                       # show agent bugs in the browser and the terminal
            traceback.print_exc()
            self._send(500, f"{type(err).__name__}: {err}", "text/plain")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--agents", default="squad_agents")
    ap.add_argument("--port", type=int, default=8010)
    args = ap.parse_args()
    Handler.squad = Squad(importlib.import_module(args.agents))
    print(f"Squad Arena: open http://localhost:{args.port}/?team=solo   (agents from {args.agents}.py)", flush=True)
    HTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
