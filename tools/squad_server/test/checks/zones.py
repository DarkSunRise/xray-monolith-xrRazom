"""Two strangers go through the same zone of the story, one after the other. Each gets the next task.

The cache of Strelok in the underground of Agroprom hands it out, once in GAMMA. Needs new characters."""
BELOW, ZONE = "l03u_agr_underground", "kat_gunslinger_cache_room"
TASK, NEXT, NOTES = "lttz_ll_visit_agro_ug", "lttz_ll_visit_barkeep", "strelok_notes"


def netid(nick, level):
    return lab.lua(f"(function() local p = XrrPlayers() for i = 1, p:GetPeerCount() do "
                   f"if p:GetPeerNicknameAt(i) == '{nick}' then return p:GetPeerNetidAt(i) end end end)()", level)


def has(client, task):
    return client.lua(f"task_manager.get_task_manager().task_info['{task}'] ~= nil and "
                      f"db.actor:get_task('{task}', true) ~= nil") == "true"


def shield(client):
    """The mutants down there are not what this is about."""
    client.lua("""do
        RegisterScriptCallback('actor_on_before_hit', function(hit, bone, flags) flags.ret_value = false end)
        RegisterScriptCallback('actor_on_update', function() db.actor.health = 1 end)
    end""")


def pick_up_notes(client):
    """A copy that lies on the ground, by hand."""
    place = lab.lua(f"""(function()
        for i = 1, 65534 do
            local one = alife():object(i)
            if one and one:section_name() == '{NOTES}' and one.parent_id == 65535 then
                return one.position.x .. ',' .. one.position.y .. ',' .. one.position.z
            end
        end
    end)()""", BELOW)
    client.lua(f"db.actor:set_actor_position(vector():set({place}))")
    wait_for(lambda: client.lua(f"""(function()
        local found
        level.iterate_nearest(db.actor:position(), 6, function(one) if one:section() == '{NOTES}' then found = one end end)
        if found then db.actor:transfer_item(found, db.actor) end
        return db.actor:object('{NOTES}') ~= nil
    end)()""") == "true", "the notes", 30)


lab.gather()
for client, nick in ((first, TRAVELLER), (second, PARTNER)):
    for info in ("living_legend_st", "lttz_ll_visit_agro_ug_task"):
        client.lua(f"db.actor:give_info_portion('{info}')")
    lab.lua(f"s3_player_host.within('{netid(nick, CORDON)}', "
            f"function() task_manager.get_task_manager():give_task('{TASK}') end)")
    wait_for(lambda: has(client, TASK), "the first task", 20)
for client in (first, second):
    client.send("guide", BELOW, 26.4, -8.3, 76.2)
for client in (first, second):
    require(client.result()["map"] == BELOW, "wrong map")
    shield(client)
for client, other in ((first, second), (second, None)):
    pick_up_notes(client)
    wait_for(lambda: has(client, NEXT), "the next task from the zone", 20)
    wait_for(lambda: not has(client, TASK), "the end of the first task", 20)
    if other:
        time.sleep(2)
        require(not has(other, NEXT) and has(other, TASK), "one squad took the step of another")
for client in (first, second):  # nobody stays with the mutants
    client.send("guide", CORDON, -221.0, -19.9, -168.2)
for client in (first, second):
    require(client.result()["map"] == CORDON, "wrong map")
wait_for(lambda: has(first, NEXT), "the task that the zone gave, on another map", 20)
