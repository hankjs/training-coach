-- Offline-only probe. The live policy still makes every decision; no rules
-- are patched and the recorded sequence state is never rewritten.
local Observer = require('FootworkCoach/lesson_observer')
local Contact = require('FootworkCoach/contact')
local M = {}

local function upvalue(fn, name)
    local i = 1
    while true do
        local key, value = debug.getupvalue(fn, i)
        assert(key, 'Production policy upvalue missing: '..name)
        if key == name then return value end
        i = i + 1
    end
end

local function source_line(fn, fragment)
    local source = debug.getinfo(fn, 'S')
    assert(source.source:sub(1, 1) == '@', 'Policy must be loaded from source')
    local file = assert(io.open(source.source:sub(2), 'r'))
    local found, n
    for line in file:lines() do
        n = (n or 0) + 1
        if n >= source.linedefined and n <= source.lastlinedefined and line:find(fragment, 1, true) then
            assert(not found, 'Ambiguous production line: '..fragment)
            found = n
        end
    end
    file:close()
    return assert(found, 'Production line missing: '..fragment)
end

local function all(checks)
    for _, value in pairs(checks) do
        if not value then return false end
    end
    return true
end

local function pose(me, other)
    -- Same broad pair and neutral-free filter as match_coverage.summarize.
    return me.action_id == 9 and me.state_name == 'WALK'
        and other.action_id == 5 and other.state_name == 'SIT'
        and Observer.free(me) and Observer.free(other)
end

local function motion_checks(p, old, state, age, mask, delta, prior_state, prior_age)
    -- Break down the actual walking/crouched predicate. Its aggregate is
    -- checked against the production upvalue below before a report is used.
    local has_history = old ~= nil
    return {
        action_age = p.action_frame == age,
        current_input = p.input_relative == mask,
        history = has_history,
        prior_action = has_history and old.action_id == p.action_id and old.state_name == prior_state,
        prior_age = has_history and old.action_frame == prior_age,
        prior_input = has_history and old.input_relative == mask,
        prior_stuns_clear = has_history and old.hitstun == 0 and old.hitstop == 0 and old.blockstun == 0,
        stable_facing = has_history and old.facing_right == p.facing_right,
        grounded = has_history and old.y == 0 and p.y == 0,
        native_previous_x = has_history and (p.previous_x == nil or p.previous_x == old.x),
        native_previous_y = p.previous_y == nil or p.previous_y == 0,
        displacement = has_history and math.abs((p.x-old.x)*(p.facing_right and 1 or -1)-delta) < .000001,
        current_state = p.state_name == state,
    }
end

function M.attach(policy, record)
    local choose = policy.choose
    local calibrated, enabled = upvalue(choose, 'calibrated'), upvalue(choose, 'enabled')
    local movement = upvalue(choose, 'movement')
    local walking, crouched = upvalue(movement, 'walking'), upvalue(movement, 'crouched')
    local gate_line = source_line(choose, 'if self.queued_mask and self.queued_mask==me.input_relative')
    local movement_line = source_line(choose, 'local command,id=movement(')
    local early_branches = {
        [source_line(choose, 'if step then return step end')] = 'sequence',
        [source_line(choose, 'if self.pending then return guard(')] = 'pending_attack',
        [source_line(choose, 'if self.retreat_until and s.frame<self.retreat_until then return output(')] = 'retreat',
    }
    -- Require the source-level condition we decompose in the report. A new
    -- calibrated distance policy needs a new diagnosis, even on all misses.
    source_line(movement, 'math.abs(d-1.9896007)<.000001 or math.abs(d-1.9751149)<.000001')
    policy.choose = function(self, s, side, topics, point, me, other, old_me, old_other)
        if not pose(me, other) then
            return choose(self, s, side, topics, point, me, other, old_me, old_other)
        end
        local d = math.abs(other.x - me.x)
        local gate = {
            queued_input = self.queued_mask ~= nil and self.queued_mask == me.input_relative,
            no_contact = not Contact.classify(other, old_other),
            no_received = not Contact.classify(me, old_me),
            calibrated = not not calibrated(s, side, me, other),
            spacing = enabled(topics, 'spacing'),
            empty_objects = s.objects ~= nil and s.objects.known == true and s.objects.count == 0,
        }
        local own = motion_checks(me, old_me, 'WALK', 1, 4, .047, 'WALK', 0)
        local opponent = motion_checks(other, old_other, 'SIT', 4, 10, 0, 'SITD', 3)
        local native = me.previous_x ~= nil or me.previous_y ~= nil or other.previous_x ~= nil or other.previous_y ~= nil
        local checks = {
            opponent_free = not not Observer.free(other),
            opposite_facing = other.facing_right == not me.facing_right,
            native_previous_complete = not native or (me.previous_x ~= nil and me.previous_y ~= nil
                and other.previous_x ~= nil and other.previous_y ~= nil),
            walking = not not walking(me, old_me, 1),
            crouched = not not crouched(other, old_other),
            discrete_distance = math.abs(d-1.9896007) < .000001 or math.abs(d-1.9751149) < .000001,
        }
        assert(all(own) == checks.walking and all(opponent) == checks.crouched, 'Motion predicate decomposition differs')
        local _, motion_id = movement(me, other, old_me, old_other, d)
        assert(all(checks) == (motion_id == 'ken-walk-heavy'), 'Movement predicate decomposition differs')
        local reached, entered, exit_line = false, false, nil
        local function hook(_, line)
            if debug.getinfo(2, 'f').func == choose then
                reached = reached or line == gate_line
                entered = entered or line == movement_line
                exit_line = line
            end
        end
        assert(not debug.gethook(), 'Probe requires exclusive debug hook')
        debug.sethook(hook, 'l')
        local ok, row = pcall(choose, self, s, side, topics, point, me, other, old_me, old_other)
        debug.sethook()
        assert(ok, row)
        assert(entered == (reached and all(gate)), 'Production outer gate trace differs')
        assert((row.motion_id == 'ken-walk-heavy') == (entered and motion_id == 'ken-walk-heavy'),
            'Production decision does not match traced gate')
        record(s, {
            reached = reached, entered = entered, gate = gate, movement = checks, own = own, opponent = opponent,
            queued_mask = self.queued_mask, old_me = old_me, old_other = old_other, motion_id = motion_id,
            exit_line = exit_line, early_branch = not reached and (early_branches[exit_line] or 'other') or nil,
            decision = row,
        })
        return row
    end
end

return M
