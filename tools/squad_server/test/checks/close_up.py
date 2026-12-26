"""The camera of a player who walks into a stalker, a mutant or another player stays still.

A body of the map is put on its drawn place every frame. One that kept falling in between was a metre
lower at every step of the physics, and the camera beside it jumped by a third of a metre."""
CAMP = -221.0, -19.9, -168.2
MEADOW = -160.3, -29.8, -230.3
AVATAR = "(function(one) return one:section() == 'xrr_avatar' end)"
# Whoever walks may walk through a player who does not give way, and that moves the camera too.
STANDING = "(function(one) return IsStalker(one) and one:movement_type() == move.stand end)"
JUMP = 0.05  # metres in one frame, up or down
AROUND = """(function()
    local all = {{}}
    level.iterate_nearest(db.actor:position(), 60, function(one)
        if #all < {0} and one:id() ~= AC_ID and one:alive() and {1}(one) then all[#all + 1] = one:id() end
    end)
    return table.concat(all, ' ')
end)()"""
# Walks into it for as long as s3_close names it, and counts what the camera does above the feet.
WALK_INTO = """do
    if not rawget(_G, 's3_close_ready') then
        rawset(_G, 's3_close_ready', true)
        RegisterScriptCallback('actor_on_update', function()
            local one = rawget(_G, 's3_close') and level.object_by_id(s3_close)
            if not one then return end
            local me = db.actor:position()
            local way = vector():set(one:position()):sub(me)
            way.y = 0
            db.actor:set_actor_direction(-way:getH())
            level.hold_action(bind_to_dik(key_bindings.kFWD))
            local up = device().cam_pos.y - me.y
            if way:magnitude() < 1.6 then
                s3_near = s3_near + 1
                if s3_up and math.abs(up - s3_up) > %s then s3_jumps = s3_jumps + 1 end
            end
            s3_up = up
        end)
    end
    local to = level.object_by_id({0}):position()
    local best, least
    for vertex in pairs(level.get_nearby_vertices(to, 3)) do
        local place = level.vertex_position(vertex)
        local miss = math.abs(place:distance_to(to) - 1.5)
        if math.abs(place.y - to.y) < 0.5 and (not least or miss < least) then best, least = place, miss end
    end
    db.actor:set_actor_position(best or to)
    rawset(_G, 's3_near', 0) rawset(_G, 's3_jumps', 0) rawset(_G, 's3_up', false) rawset(_G, 's3_close', {0})
    level.press_action(bind_to_dik(key_bindings.kFWD))
end""" % JUMP


def shaken(name, one):
    """Frames beside it, and those of them in which the camera jumped."""
    first.lua(WALK_INTO.format(one))
    time.sleep(2.5)
    near, jumps = map(int, first.lua("s3_near .. ' ' .. s3_jumps").split())
    first.lua("do rawset(_G, 's3_close', false) level.release_action(bind_to_dik(key_bindings.kFWD)) end")
    print(f"{name} {one}: {near} frames beside it, {jumps} jumps", flush=True)
    return near, jumps


def around(kind, most):
    return [int(one) for one in first.lua(AROUND.format(most, kind)).split()]


walk = Walk(lab, first)
walk.visit(CORDON, *CAMP)
# The physics takes 100 steps a second. Only with more frames than that do some of them have no step.
first.lua("get_console():execute('r__framelimit 144')")
try:
    wait_for(lambda: len(around(STANDING, 9)) > 3, "the people of the camp", 30)
    seen = [shaken("stalker", one) for one in around(STANDING, 6)]

    walk.move(*CAMP)
    partner = second.lua("(function() local at = db.actor:position() return at.x .. ',' .. at.y .. ',' .. at.z end)()")
    walk.move(*partner.split(","))
    wait_for(lambda: around(AVATAR, 1), "the other player", 20)
    seen.append(shaken("player", around(AVATAR, 1)[0]))

    # Far from the camp, whose people would kill it at once. A dog comes to a player by itself.
    dog = lab.lua("(function() local at = vector():set(%s, %s, %s) return alife():create('dog_weak_brown', at, "
                  "level.vertex_id(at), db.actor:game_vertex_id()).id end)()" % MEADOW, CORDON)
    walk.move(*MEADOW)
    wait_for(lambda: around("IsMonster", 1), "the dog " + dog, 30)
    seen.append(shaken("dog", around("IsMonster", 1)[0]))
finally:
    first.lua("get_console():execute('r__framelimit 0')")
require(sum(near for near, _ in seen) > 400, "the player was hardly beside anybody")
# One jump is the way there, and another player may give way late. The fault made it jump all the time
require(all(jumps <= 1 + near / 20 for near, jumps in seen), "the camera shakes")
