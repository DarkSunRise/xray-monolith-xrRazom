"""Scripts take calls out of the engine's queue while the queue runs: their own, earlier and later ones."""
lab.lua("""do
    rawset(_G, 's3_calls', { rounds = 0, ran = 0, wrong = 0 })
    local count = s3_calls
    local function round()
        local calls, gone = {}, {}
        for i = 1, 9 do
            local function ready() if gone[i] then count.wrong = count.wrong + 1 end return true end
            local function act()
                count.ran = count.ran + 1
                local victims = i == 5 and { 1, 2, 5, 6, 9 } or i == 8 and { 8, 7 } or {}
                for _, other in ipairs(victims) do
                    gone[other] = true
                    level.remove_call(calls[other].ready, calls[other].act)
                end
                if i == 8 then
                    count.rounds = count.rounds + 1
                    if count.rounds < 300 then round() end
                end
            end
            calls[i] = { ready = ready, act = act }
        end
        for i = 1, 9 do level.add_call(calls[i].ready, calls[i].act) end
    end
    round()
end""")
wait_for(lambda: lab.lua("s3_calls.rounds") == "300", "300 rounds", 60)
require(lab.lua("s3_calls.wrong") == "0", "a call that was taken out has run")
require(lab.lua("s3_calls.ran") == str(300 * 7), "calls that nobody has taken out did not run: " + lab.lua("s3_calls.ran"))
