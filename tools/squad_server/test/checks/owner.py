"""Everybody hears the owner, and is back after a restart of the world that was announced."""
GREETING = "Сегодня вечером общий рейд"
logs = {client: log_for(lab.root / client.role / "appdata") for client in (first, second)}
began = {client: log.stat().st_size for client, log in logs.items()}


def heard(client):
    text = logs[client].read_bytes()[began[client]:].decode("cp1251")
    return [line.split("the owner says: ")[1].strip() for line in text.splitlines() if "the owner says: " in line]


lab.gather()
lab.owner("say", GREETING)
wait_for(lambda: all(heard(client) == [GREETING] for client in logs), "everybody to hear the owner", 20)
for client in logs:
    client.send("outage")
since = len(lab.lines())
lab.owner("restart", "--minutes", "1")
lab.said("st_s3_restarting 1", since)
require({client.result()["map"] for client in logs} == {CORDON}, "not back after the restart")
for client in logs:
    warnings = heard(client)[1:]
    require(len(warnings) == 1 and "1" in warnings[0] and "st_s3" not in warnings[0], f"{client.role} heard {warnings}")
