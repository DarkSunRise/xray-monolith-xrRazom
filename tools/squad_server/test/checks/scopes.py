"""The server's scripts work for one player, or look at the nearest one, and then it is nobody's work again."""
lab.lua("""(function()
    local p, host = s3_player_host, db.actor
    local function rest(when)
        assert(p.id() == p.NOBODY and p.squad() == p.NOBODY and not p.busy() and db.actor == host, "not at rest after " .. when)
    end
    rest("start")
    local tasks = task_manager.get_task_manager()
    local world, squads = tasks.task_info, {}
    for i = 1, XrrPlayers():GetPeerCount() do
        local id, nick = XrrPlayers():GetPeerNetidAt(i), XrrPlayers():GetPeerNicknameAt(i)
        p.within(id, function()
            assert(p.id() == id and p.nick() == nick, "whose work is it")
            assert(tasks.task_info ~= world, "the world's journal in a player's work")
            squads[p.squad()] = tasks.task_info
            p.within(p.NOBODY, function() assert(tasks.task_info == world, "nested") end)
            assert(tasks.task_info == squads[p.squad()], "not back from nested work")
        end)
        rest("work")
        assert(not pcall(p.within, id, error, "on purpose"))
        rest("an error in work")
    end
    assert(tasks.task_info == world)
    local one = xrr_patch_common.alive_proxies()[1]
    assert(p.near(one:position(), function() return db.actor:id() end) == one:id(), "not the nearest player")
    assert(p.distance(one:position()) < 1, "distance")
    assert(not pcall(p.near, one:position(), error, "on purpose"))
    rest("near")
    return true
end)()""")
