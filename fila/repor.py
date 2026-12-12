#!/usr/bin/env python3
"""Mantém no máximo LIMITE posts agendados por canal no Buffer (Modo Advocacia).

Só conta e mexe nos posts desta central (ids em nossos.json). Posts feitos
por outras pessoas ou outras conversas são ignorados.

- Se um canal tem mais que LIMITE agendados, tira do Buffer os mais distantes
  e guarda em fila.json (texto, imagens e horário ficam salvos).
- Se tem menos, repõe com os próximos de fila.json daquele canal.

Uso: python3 fila/repor.py            (faz de verdade)
     python3 fila/repor.py --teste    (só mostra o que faria)
A chave é injetada pelo proxy em api.buffer.com (Authorization: Bearer dummy).
"""
import json, os, subprocess, sys
from datetime import datetime, timezone

LIMITE = 5
ORG = "6b16d0102377417cd36fa1f5"
CANAIS = {
    "6b16d0485ead0a865d465cf6": "instagram",
    "6b16d05e5ead0a865d465ddb": "facebook",
    "6b1c206e5ead0a865d98025b": "tiktok",
}
AQUI = os.path.dirname(os.path.abspath(__file__))
FILA = os.path.join(AQUI, "fila.json")
NOSSOS = os.path.join(AQUI, "nossos.json")  # ids dos posts que esta central agendou
TESTE = "--teste" in sys.argv


def gql(query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}})
    out = subprocess.run(
        ["curl", "-s", "https://api.buffer.com/graphql",
         "-H", "Authorization: Bearer dummy",
         "-H", "Content-Type: application/json", "--data-binary", "@-"],
        input=body, capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    if d.get("errors"):
        raise SystemExit("Erro do Buffer: " + json.dumps(d["errors"], ensure_ascii=False))
    return d["data"]


def agendados(nossos):
    q = """query($org: OrganizationId!){ posts(input:{organizationId:$org, filter:{status:[scheduled]}}, first:100){
      edges{ node{ id dueAt channelId text assets{ __typename source }
        metadata{ __typename ... on InstagramPostMetadata{ type shouldShareToFeed } ... on FacebookPostMetadata{ type } } } } } }"""
    por = {c: [] for c in CANAIS}
    for e in gql(q, {"org": ORG})["posts"]["edges"]:
        n = e["node"]
        if n["channelId"] in por and n["id"] in nossos:
            por[n["channelId"]].append(n)
    for c in por:
        por[c].sort(key=lambda n: n["dueAt"])
    return por


def para_fila(n):
    meta = {}
    m = n.get("metadata") or {}
    if m.get("__typename") == "InstagramPostMetadata":
        meta = {"instagram": {"type": m["type"], "shouldShareToFeed": m.get("shouldShareToFeed", True)}}
    elif m.get("__typename") == "FacebookPostMetadata":
        meta = {"facebook": {"type": m["type"]}}
    return {"canal": CANAIS[n["channelId"]], "channelId": n["channelId"], "dueAt": n["dueAt"],
            "text": n["text"], "imagens": [a["source"] for a in n["assets"] if a["__typename"] == "ImageAsset"],
            "metadata": meta}


def criar(item):
    q = """mutation($i: CreatePostInput!){ createPost(input:$i){ __typename
      ... on PostActionSuccess{ post{ id dueAt } } ... on MutationError{ message } } }"""
    i = {"channelId": item["channelId"], "text": item["text"], "dueAt": item["dueAt"],
         "mode": "customScheduled", "schedulingType": "automatic", "needsApproval": False,
         "assets": [{"image": {"url": u}} for u in item.get("imagens", [])]}
    if item.get("metadata"):
        i["metadata"] = item["metadata"]
    r = gql(q, {"i": i})["createPost"]
    if r["__typename"] != "PostActionSuccess":
        raise RuntimeError(r.get("message") or r["__typename"])
    return r["post"]["id"]


def apagar(pid):
    q = """mutation($id: PostId!){ deletePost(input:{id:$id}){ __typename ... on MutationError{ message } } }"""
    r = gql(q, {"id": pid})["deletePost"]
    if r["__typename"] != "DeletePostSuccess":
        raise RuntimeError(r.get("message") or r["__typename"])


def main():
    fila = json.load(open(FILA)) if os.path.exists(FILA) else []
    nossos = set(json.load(open(NOSSOS))) if os.path.exists(NOSSOS) else set()

    def salvar():
        json.dump(fila, open(FILA, "w"), ensure_ascii=False, indent=1)
        json.dump(sorted(nossos), open(NOSSOS, "w"), indent=1)
    agora = datetime.now(timezone.utc)
    por = agendados(nossos)
    log = []
    for cid, nome in CANAIS.items():
        posts = por[cid]
        # 1) passou do limite: guarda os mais distantes na fila e tira do Buffer
        for n in posts[LIMITE:]:
            log.append(f"{nome}: tira do Buffer e guarda na fila {n['dueAt']} {n['text'][:40]!r}")
            if not TESTE:
                fila.append(para_fila(n))
                salvar()
                apagar(n["id"])
                nossos.discard(n["id"])
                salvar()
        qtd = min(len(posts), LIMITE)
        # 2) abaixo do limite: repõe com os próximos da fila
        pend = sorted([f for f in fila if f["channelId"] == cid], key=lambda f: f["dueAt"])
        for item in pend:
            if qtd >= LIMITE:
                break
            quando = datetime.fromisoformat(item["dueAt"].replace("Z", "+00:00"))
            if quando <= agora:
                log.append(f"{nome}: ATENÇÃO, horário já passou, não agendei {item['dueAt']} {item['text'][:40]!r}")
                continue
            log.append(f"{nome}: agenda {item['dueAt']} {item['text'][:40]!r}")
            if not TESTE:
                nossos.add(criar(item))
                fila.remove(item)
                salvar()
            qtd += 1
        resta = len([f for f in fila if f["channelId"] == cid])
        log.append(f"{nome}: {qtd} agendados nossos, {resta} na fila")
    if not TESTE:
        fila.sort(key=lambda f: (f["dueAt"], f["canal"]))
        salvar()
    print(("[TESTE] " if TESTE else "") + "\n".join(log))
    if not TESTE:
        # grava fila.json e nossos.json no repo, para a próxima rodada saber o que é nosso
        raiz = os.path.dirname(AQUI)
        subprocess.run(["git", "-C", raiz, "add", "fila/fila.json", "fila/nossos.json"], check=True)
        if subprocess.run(["git", "-C", raiz, "diff", "--cached", "--quiet"]).returncode:
            hoje = datetime.now().strftime("%d/%m")
            subprocess.run(["git", "-C", raiz, "commit", "-qm", f"Fila: reposição de {hoje}"], check=True)
            r = subprocess.run(["git", "-C", raiz, "push", "-q", "origin", "HEAD"])
            print("push ok" if r.returncode == 0 else "ATENÇÃO: push falhou, faça git push à mão")


if __name__ == "__main__":
    main()
