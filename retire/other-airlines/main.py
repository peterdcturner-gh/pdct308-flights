"""The old Other Airlines app now lives in the Flights app's Airlines tab (Flights v2.7, 24 Dec 2026).
Every address sends people there. sw.js removes the old app's offline copy from phones."""
import os
from flask import Flask, redirect, Response
app = Flask(__name__)
NEW = "https://flights-pssr33fzea-ts.a.run.app/airlines/"
SW = """self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.map(k=>caches.delete(k))))
 .then(()=>self.registration.unregister()).then(()=>self.clients.matchAll()).then(cs=>cs.forEach(c=>c.navigate(c.url))));});"""

@app.get("/sw.js")
def sw():
    return Response(SW, mimetype="application/javascript", headers={"Cache-Control": "no-cache"})

@app.get("/", defaults={"p": ""})
@app.get("/<path:p>")
def go(p):
    return redirect(NEW, 302)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)))
