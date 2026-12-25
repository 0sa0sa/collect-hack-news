-- driver.lua: run the mGBA test suite under `mgba-headless --script driver.lua`.
-- Same button sequence as harness/suite-run.c, but no C and no rebuild:
-- press A on each suite, wait for its "passes/total" line on the suite's own
-- text grid in RAM, press B, move down, write JSON, exit.
--   SUITE_TEXTGRID=0x... SUITE_OUT=out.json mgba-headless --script driver.lua suite.gba
local GRID = tonumber(os.getenv("SUITE_TEXTGRID"))  -- address of `textGrid` (from suite.elf)
local OUT = os.getenv("SUITE_OUT")
local STRIDE, NSUITES, TIMEOUT = 32, 13, 36000      -- the 14th suite (video) has no run step

local function row(r, col, len)                     -- one line of the 32x32 text grid
  return (emu:readRange(GRID + r * STRIDE + col, len):gsub("%z.*", ""))
end

local function wait(n) for _ = 1, n do coroutine.yield() end end
local function press(key)
  emu:addKey(key); wait(2); emu:clearKey(key); wait(4)
end

local results = {}
local function run()
  wait(30)                                          -- boot to the menu
  for _ = 1, NSUITES do
    press(C.GBA_KEY.A)
    local name, p, t
    for _ = 1, TIMEOUT do
      if row(4, 11, 10) == "Testing..." then name = row(1, 0, 31) end
      p, t = row(1, 21, 9):match("^%s*(%d+)/(%d+)")
      if p then break end
      wait(1)
    end
    if not p then error("suite timed out after " .. TIMEOUT .. " frames") end
    name = name or row(1, 0, 21):gsub("%s+$", "")  -- suite finished within one frame
    results[#results + 1] = { name = name, passes = tonumber(p), total = tonumber(t) }
    wait(4); press(C.GBA_KEY.B); press(C.GBA_KEY.DOWN)
  end
end

local co = coroutine.create(run)
callbacks:add("frame", function()
  local ok, err = coroutine.resume(co)
  if not ok then console:error(err); os.exit(1) end
  if coroutine.status(co) ~= "dead" then return end
  local f, P, T = assert(io.open(OUT, "w")), 0, 0
  f:write('{\n  "tool": "mgba-headless + driver.lua",\n  "frames": ', emu:currentFrame(), ',\n  "suites": [\n')
  for i, s in ipairs(results) do
    f:write(string.format('    {"name": "%s", "passes": %d, "total": %d}%s\n', s.name, s.passes, s.total,
      i < #results and "," or ""))
    P, T = P + s.passes, T + s.total
  end
  f:write(string.format('  ],\n  "passes": %d,\n  "total": %d\n}\n', P, T))
  f:close()
  print(string.format("%d suites, %d/%d passed, %d frames", #results, P, T, emu:currentFrame()))
  os.exit(0)
end)
