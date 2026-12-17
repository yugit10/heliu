import os
import sqlite3
import json
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

import providers
import routing
import projects
import workbench
import memory
import vault
import workspace
import coding
import dispatch
import performance
from workflow import packed_prompt
import artifacts
from learning import learn
from quotas import Quotas, QuotaHistory
from engine import Engine
from example import example
from workflow import ROLES, build_prompt, new_steps

ROOT = Path(__file__).resolve().parent


def field(value, maximum):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= maximum:
        raise ValueError(f"请输入 1 到 {maximum} 个字符")
    return value.strip()


def payload():
    data = request.get_json()
    if not isinstance(data, dict):
        raise ValueError("请求格式有误")
    return data


def validate_roles(data):
    options = providers.catalog()
    roles = {}
    if not isinstance(data, dict):
        raise ValueError("缺少角色配置")
    for key in ROLES:
        item = data.get(key)
        if not isinstance(item, dict):
            raise ValueError("缺少角色配置")
        provider = field(item.get("provider"), 64)
        if provider not in options or provider == "claude":
            raise ValueError("请选择自动接入渠道")
        roles[key] = dict(name=field(item.get("name"), 16), brief=field(item.get("brief"), 500),
                          provider=provider)
    return roles


def create_app(db_path=None, invoke=providers.invoke):
    app = Flask(__name__)
    app.json.sort_keys = False
    app.json.ensure_ascii = False
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    prefs = None
    if not db_path:
        providers.DATA.mkdir(exist_ok=True)
        db_path = providers.DATA / "runs.sqlite"
        prefs = providers.DATA / "team.json"
        providers.restore()
    engine = Engine(db_path, invoke)
    performance.register(app,engine,payload)
    quotas = Quotas()
    history_store = QuotaHistory(db_path)
    spaces = projects.register(app,db_path,payload,validate_roles)
    artifacts.register(app,engine,payload)
    notes=vault.register(app,engine,spaces,payload)
    mem=memory.register(app,engine,spaces,payload)
    workspace.register(app,engine,payload)
    engine.on_call = quotas.invalidate
    app.extensions["engine"] = engine
    token = os.getenv("HELIU_SESSION")

    @app.before_request
    def local_only():
        if token and request.cookies.get("heliu") != token:
            return jsonify(error="请从合流桌面应用访问"), 403
        host = request.host.split(":")[0]
        origin = request.headers.get("Origin")
        if (host not in ("127.0.0.1", "localhost") or
                (origin and origin != request.host_url.rstrip("/")) or
                request.headers.get("Sec-Fetch-Site") == "cross-site"):
            return jsonify(error="仅允许本机同源访问"), 403
        if request.method == "POST" and not request.is_json:
            return jsonify(error="需要 JSON 格式"), 415

    @app.after_request
    def secure(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        return response

    @app.errorhandler(ValueError)
    def invalid(exc):
        return jsonify(error=str(exc)), 400

    @app.errorhandler(KeyError)
    def missing(exc):
        return jsonify(error="任务或步骤不存在"), 404

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return jsonify(error=exc.description), exc.code

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/render/<path:name>")
    def assets(name):
        if not name.endswith((".js",".css",".woff2")):
            raise KeyError(name)
        return send_from_directory(ROOT/".local"/"render",name)

    @app.get("/api/setup")
    def setup():
        team = None
        if prefs and prefs.exists():
            try:
                team = json.loads(prefs.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        settings = read_settings()
        return jsonify(roles=ROLES, team=team, providers=providers.catalog(), steps=new_steps(), example=example(),
                       autoModels=bool(prefs and providers.agy_path()),strengths=coding.STRENGTHS,
                       dispatch=dispatch.strategy(engine.path),strategies=dispatch.MODES,
                       settings=settings, google=providers.google_info(),models=providers.model_options(),codexDefault=providers.local_default())

    def read_settings():
        settings = routing.policy({})
        if prefs and (prefs.parent / "limits.json").exists():
            try:
                settings = routing.policy(json.loads((prefs.parent / "limits.json").read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        return settings

    workbench.register(app,engine,quotas,payload,spaces,read_settings)
    coding.register(app,engine,spaces,quotas,read_settings,payload)

    @app.post("/api/settings")
    def settings():
        obj=payload()
        p = routing.policy(obj)
        if obj.get("project"):
            with spaces.lock:
                space=spaces.get(field(obj["project"],32))
                space["settings"]=p
                spaces.save(space)
            return jsonify(p)
        if prefs:
            (prefs.parent / "limits.json").write_text(json.dumps(p), encoding="utf-8")
        return jsonify(p)

    @app.post("/api/google")
    def google():
        error=""
        try:info=providers.refresh_google()
        except (ValueError,OSError):
            info=providers.google_info()
            error="反重力列表刷新失败，沿用上次结果" if info.get("ids") else "反重力列表不可用，请检查登录和网络"
        return jsonify(google=info,providers=providers.catalog(),models=providers.model_options(),
                       codexDefault=providers.local_default(),modelError=error)

    @app.post("/api/team")
    def team():
        obj=payload()
        if obj.get("project"):
            with spaces.lock:
                p=spaces.get(field(obj["project"],32))
                p["roles"]=validate_roles(obj["roles"])
                spaces.save(p)
            return jsonify(ok=True)
        roles = validate_roles(obj)
        if prefs:
            prefs.write_text(json.dumps(roles, ensure_ascii=False), encoding="utf-8")
        return jsonify(ok=True)

    @app.post("/api/key")
    def key():
        obj = payload()
        with quotas.locks["deepseek"]:
            providers.set_key(obj.get("key"), obj.get("save") is True if prefs else None)
            quotas.data.pop("deepseek",None)
        return jsonify(providers.catalog())

    @app.post("/api/quota/<name>")
    def quota(name):
        item=quotas.read(name)
        try:
            history_store.record(name,item)
        except sqlite3.Error:
            app.logger.warning("Quota history could not be updated")
        return jsonify(item)

    @app.get("/api/quota-history")
    def history_week():
        return jsonify(history_store.week())

    @app.get("/api/changes")
    def changes():
        return jsonify(dirty=list(quotas.dirty), spent=engine.ledger.today()/1e6,dispatch=dispatch.strategy(engine.path))

    @app.get("/api/runs")
    def history():
        return jsonify(engine.history())

    @app.post("/api/preview")
    @app.post("/api/runs")
    def start():
        obj = payload()
        goal = field(obj.get("goal"), 12000)
        roles = validate_roles(obj.get("roles"))
        snapshot=spaces.snapshot(obj,defer=True)
        snapshot["profiles"]=providers.profiles(obj.get("profiles",{}))
        if obj.get("accept"):
            snapshot["criteria"]=field(obj["accept"],800)
        snapshot.update(compactInput=obj.get("compactInput") is True,staged=obj.get("staged") is True)
        notes.attach(obj,snapshot)
        mem.attach(obj,snapshot,goal)
        if len(snapshot.get("context",""))+len(goal)>19000:
            raise ValueError("任务与项目资料合计超过 19000 字，请缩短。")
        options=quotas.options()
        options["deepseek"]["spent"]=engine.ledger.today()/1e6
        settings=spaces.get(obj["project"]).get("settings") if obj.get("project") else None
        p = routing.prepare(goal, roles, obj.get("settings",settings or read_settings()), options, obj.get("important") is True, obj.get("size","auto"))
        mode=dispatch.strategy(engine.path)
        if obj.get("dispatch",mode)!=mode:raise ValueError("调度策略已切换，请刷新后重新预览")
        dispatch.plan(p,mode,goal,options,obj.get("size","auto"),obj.get("important") is True)
        if obj.get("economy") is True:
            if obj.get("important") or obj.get("size")!="quick":
                raise ValueError("节省模式仅支持直答")
            p.update(total=1,rounds=0)
            if any(k in p["allowed"] for k in ("codex","agy")):
                p["allowed"].pop("deepseek",None)
        learn(engine.path,obj.get("project") or "",p)
        steps = new_steps(p["shape"])
        plan = routing.allocate(p, steps)
        if not plan:
            raise ValueError("可用渠道的调用上限或余额不足，请配置密钥或调整额度。")
        if request.path == "/api/preview":
            initial=dict(snapshot,goal=goal,roles=roles,steps=steps,routing=p)
            for k,s in steps.items():
                s["provider"]=plan[k]
                s["inputInfo"]=packed_prompt(initial,k)[1]
            return jsonify(context=snapshot.get("context",""),fileReport=snapshot.get("fileReport",[]),plan=plan, references=snapshot["references"],digest=snapshot["digest"],routing=p, steps=steps, sources=snapshot.get("sources",[]),memoryUsed=snapshot.get("memoryUsed",False))
        if "plan" in obj and plan != obj["plan"]:
            raise ValueError("模型状态已变化，请重新核对分工。")
        return jsonify(engine.start(goal, roles, p, snapshot)), 201

    @app.get("/api/runs/<rid>/handoff")
    def handoff(rid):
        from artifacts import version
        from contextpack import excerpt
        run=engine.get(rid)
        source=run["goal"]
        parts=["前一任务目标（可能为摘录）\n"+excerpt(source,2500,source[:300])]
        parts.extend("补充要求\n"+note for note in run.get("steering",[]))
        done=[s for s in run["steps"].values() if s.get("output")]
        if run["steps"]["final"].get("output"):done=[run["steps"]["final"]]
        for s in done:
            content=version(s,s.get("adopted",-1))
            parts.append(s["title"]+"（参考摘录）\n"+excerpt(content,4300//len(done),source))
        parts.append("下一步要求（请填写）")
        return jsonify(text="\n\n".join(parts))

    @app.get("/api/runs/<rid>")
    def get(rid):
        with engine.lock:
            run=engine.get(rid)
            run["contextPending"]=[stamp for task,stamp,key in engine.pending_windows if task==rid]
        # Older tasks did not keep their exact prompts. Never write estimates back to history.
        for a in run.get("routing",{}).get("attempts",[]):
            if "inputInfo" in a or "extra" in a:continue
            step=run["steps"].get(a.get("key"))
            if not step or step.get("started")!=a.get("time"):continue
            try:
                a["inputInfo"]=packed_prompt(run,a["key"])[1]
                a["historic"]=True
                a["usage"]=step.get("usage",{})
            except (KeyError,TypeError,StopIteration):
                continue
        return jsonify(run)

    @app.post("/api/runs/<rid>/<action>")
    def change(rid, action):
        if engine.get(rid).get("dev"):raise ValueError("请在工程工作台中管理此任务")
        if action=="pause":
            return jsonify(engine.pause(rid))
        if action=="steer":
            return jsonify(engine.steer(rid,field(payload().get("note"),600)))
        if action == "stop":
            return jsonify(engine.cancel(rid))
        if action == "resume":
            return jsonify(engine.resume(rid))
        if action == "delete":
            engine.delete(rid)
            return jsonify(ok=True)
        if action == "submit":
            obj = payload()
            return jsonify(engine.submit(rid, field(obj.get("key"), 32), field(obj.get("output"), 60000)))
        if action == "reroute":
            obj = payload()
            target = field(obj.get("provider"), 64)
            if target == "claude" or not providers.catalog().get(target, {}).get("ready"):
                raise ValueError("接入方式不可用")
            return jsonify(engine.reroute(rid, field(obj.get("key"), 32), target))
        raise KeyError(action)

    @app.get("/api/runs/<rid>/prompt/<key>")
    def prompt(rid, key):
        run = engine.get(rid)
        if run["steps"][key]["status"] == "pending":
            raise ValueError("上游工作尚未完成")
        return jsonify(prompt=run["steps"][key].get("inputCopy") or build_prompt(run, key))

    return app


def desktop():
    import sys
    from werkzeug.serving import make_server
    from threading import Thread
    import logging
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app = create_app()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    Thread(target=server.serve_forever, daemon=True).start()
    print(server.server_port, flush=True)
    try:
        sys.stdin.readline()
    finally:
        server.shutdown()
        engine = app.extensions["engine"]
        for item in engine.history():
            if item["status"] in ("running", "waiting"):
                try:
                    engine.cancel(item["id"])
                except ValueError:
                    pass
        import threading
        for worker in threading.enumerate():
            if worker.name.endswith("(execute)"):
                worker.join(3)


if __name__ == "__main__" and os.getenv("HELIU_SESSION"):
    desktop()
elif __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.getenv("HELIU_PORT", "8177")),
                     debug=False, use_reloader=False, threaded=True)
