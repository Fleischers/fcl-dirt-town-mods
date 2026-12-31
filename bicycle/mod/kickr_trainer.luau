--!nonstrict
-- Wahoo Kickr Core 2 Two-Way Extended Luau Bridge Script (`step` context).
-- Works both on `kickr_trainer_buggy` and as a drop-in `step` script on any Format 2 vehicle!
--
-- Capabilities:
--  1. Reads vehicle pitch / terrain slope (%) via fused 60 Hz physical `pitch_sensor` joint
--     (with longitudinal acceleration dV/dt compensation) + Extended Luau `terrain.height(x, z)`.
--  2. Reads surface & wheel-slip drag via Extended Luau `terrain.material(x, z)` / `terrain.water(x, z)`
--     fused with drivetrain slip estimation (`machine.rpm()`, `machine.forward_speed()`, `machine.drive_load()`).
--  3. Streams `[KICKR_RESISTANCE] {json}` at 10 Hz via Extended Luau `loader.log` (tailed live by `/bridge`)
--     and writes/reads atomic JSON files directly if an unlocked `io` table is available.
--  4. Renders an on-screen debug overlay (`loader.gauge` bars + toggleable `H` / Xbox `Y` live HUD toast):
--     `Watts | Cadence | Slope % | Target Resistance % | Throttle %`.

local FULL_THROTTLE_WATTS = 260
local DEADZONE_WATTS = 25
local MIN_GRADE_PCT = -8.0
local MAX_GRADE_PCT = 16.0
local SURFACE_BOOST_PCT = 2.5

-- Access Extended Luau tables injected by DirtTownModLoader (`extended luau = true`)
local g = (_G or {}) :: any
local extLoader = rawget(g, "loader") or (loader :: any)
local extWorld = rawget(g, "world") or (world :: any)
local extTerrain = rawget(g, "terrain") or (terrain :: any)
local extStore = rawget(g, "store") or (store :: any)
local extIo = rawget(g, "io")

-- Probe whether this vehicle has the built-in 60 Hz gravity inclinometer hinge (`pitch_sensor`)
local hasPitchJoint = pcall(function()
	return machine.joint("pitch_sensor")
end)

local hudEnabled = true
if type(extStore) == "table" and extStore.kickr_hud_enabled ~= nil then
	hudEnabled = extStore.kickr_hud_enabled == true
end

local prevSpeed = 0.0
local smoothSlopePct = 0.0
local smoothTargetGradePct = 0.0
local prevPosX: number? = nil
local prevPosY: number? = nil
local prevPosZ: number? = nil
local headingX = 0.0
local headingZ = 1.0

local ipcAccumulator = 0.0
local hudAccumulator = 0.0
local seq = 0

-- Optional direct file IPC state (used automatically if Extended Luau environment exposes `io.open`)
local bridgeWatts: number? = nil
local bridgeCadence: number? = nil
local tempDir = ""
if extIo ~= nil then
	local okEnv, osTbl = pcall(function()
		return rawget(g, "os")
	end)
	if okEnv and type(osTbl) == "table" and type(osTbl.getenv) == "function" then
		tempDir = (osTbl.getenv("TEMP") or osTbl.getenv("TMP") or "") .. "\\dirt-town-kickr"
	end
end

local SURFACE_DRAG: { [string]: number } = {
	asphalt = 1.00,
	road = 1.05,
	concrete = 1.00,
	paved = 1.00,
	rock = 1.15,
	gravel = 1.22,
	compact = 1.18,
	dirt = 1.40,
	soil = 1.42,
	grass = 1.38,
	sand = 1.62,
	clay = 1.68,
	snow = 1.55,
	mud = 1.85,
	water = 2.05,
}

local function clamp(v: number, lo: number, hi: number): number
	if v < lo then return lo end
	if v > hi then return hi end
	return v
end

local function queryPlayerPosition(): (number?, number?, number?)
	if type(extLoader) == "table" and type(extLoader.player_pos) == "function" then
		local ok, a, b, c = pcall(extLoader.player_pos)
		if ok then
			if type(a) == "table" then
				return tonumber(a.x or a[1]), tonumber(a.y or a[2]), tonumber(a.z or a[3])
			elseif type(a) == "number" and type(b) == "number" and type(c) == "number" then
				return a, b, c
			end
		end
	end
	return nil, nil, nil
end

local function detectSurface(wx: number?, wz: number?, slipRatio: number): (string, number)
	local surfName = "dirt"
	local mult = 1.35

	if type(extTerrain) == "table" and wx ~= nil and wz ~= nil then
		-- Check standing water first
		if type(extTerrain.water) == "function" then
			local okW, wDepth = pcall(extTerrain.water, wx, wz)
			if okW and type(wDepth) == "number" and wDepth > 0.06 then
				return "water", 2.05
			end
		end

		if type(extTerrain.material) == "function" then
			local okM, mat = pcall(extTerrain.material, wx, wz)
			if okM and mat ~= nil then
				local matStr = string.lower(tostring(mat))
				for key, dragVal in pairs(SURFACE_DRAG) do
					if string.find(matStr, key, 1, true) ~= nil then
						surfName = key
						mult = dragVal
						break
					end
				end
			end
		end
	end

	-- Wet weather / mud escalation via Extended Luau `world` weather
	if type(extWorld) == "table" then
		local okWet, wetness = pcall(function()
			return if type(extWorld.wetness) == "function" then extWorld.wetness() else extWorld.wetness
		end)
		if okWet and type(wetness) == "number" and wetness > 0.45 and (surfName == "dirt" or surfName == "soil") then
			surfName = "mud"
			mult = math.max(mult, 1.75)
		end
	end

	-- Escalate surface resistance if heavy drivetrain wheel-slip / bogging is detected
	if slipRatio > 0.45 and mult < 1.65 then
		surfName = "mud"
		mult = clamp(mult + slipRatio * 0.45, 1.0, 2.15)
	end

	return surfName, mult
end

local function computeSlopePct(dt: number, fwdSpeed: number, accelMps2: number, wx: number?, wy: number?, wz: number?): number
	-- Primary sensor: 60 Hz gravity-pendulum inclinometer joint with dV/dt inertial compensation
	if hasPitchJoint then
		local rawDeg = -machine.joint("pitch_sensor")
		local accelTiltDeg = math.deg(math.atan2(clamp(accelMps2, -6.0, 6.0), 9.81))
		local truePitchDeg = clamp(rawDeg - accelTiltDeg, -35.0, 35.0)
		return math.tan(math.rad(truePitchDeg)) * 100.0
	end

	-- Fallback for vehicles without `pitch_sensor`: Extended Luau 3D trajectory + `terrain.height` differential
	if wx ~= nil and wy ~= nil and wz ~= nil then
		if prevPosX ~= nil and prevPosY ~= nil and prevPosZ ~= nil then
			local dx = wx - prevPosX
			local dy = wy - prevPosY
			local dz = wz - prevPosZ
			local horiz = math.sqrt(dx * dx + dz * dz)
			if horiz > 0.08 then
				local dirSign = if fwdSpeed >= -0.1 then 1.0 else -1.0
				headingX = (dx / horiz) * dirSign
				headingZ = (dz / horiz) * dirSign
				return clamp((dy / horiz) * 100.0 * dirSign, -35.0, 35.0)
			end
		end

		if type(extTerrain) == "table" and type(extTerrain.height) == "function" then
			local halfWheelbase = 1.25
			local okF, hFront = pcall(extTerrain.height, wx + headingX * halfWheelbase, wz + headingZ * halfWheelbase)
			local okR, hRear = pcall(extTerrain.height, wx - headingX * halfWheelbase, wz - headingZ * halfWheelbase)
			if okF and okR and type(hFront) == "number" and type(hRear) == "number" then
				return clamp(((hFront - hRear) / (2.0 * halfWheelbase)) * 100.0, -35.0, 35.0)
			end
		end
	end

	return smoothSlopePct
end

local function tryPollTelemetryFile(): ()
	if extIo == nil or tempDir == "" then return end
	pcall(function()
		local f = extIo.open(tempDir .. "\\telemetry.json", "r")
		if not f then return end
		local raw = f:read("*a")
		f:close()
		if type(raw) == "string" then
			local w = string.match(raw, '"watts"%s*:%s*(%d+)')
			local c = string.match(raw, '"cadenceRpm"%s*:%s*(%d+)')
			if w then bridgeWatts = tonumber(w) end
			if c then bridgeCadence = tonumber(c) end
		end
	end)
end

local function emitResistanceToBridge(
	slopePct: number,
	surface: string,
	surfaceMult: number,
	slipRatio: number,
	fwdSpeed: number,
	throttleVal: number
): ()
	seq += 1
	local jsonPayload = string.format(
		'{"seq":%d,"slopePct":%.2f,"surface":"%s","surfaceMultiplier":%.2f,"slipRatio":%.2f,"speedMps":%.2f,"gameThrottle":%.3f}',
		seq,
		slopePct,
		surface,
		surfaceMult,
		slipRatio,
		fwdSpeed,
		throttleVal
	)

	-- 1. Stock DirtTownModLoader Extended Luau channel (`mods/modloader.log` tailed by Node.js bridge)
	if type(extLoader) == "table" and type(extLoader.log) == "function" then
		pcall(extLoader.log, "[KICKR_RESISTANCE] " .. jsonPayload)
	end

	-- 2. Optional direct atomic file channel if `io.open` is unlocked
	if extIo ~= nil and tempDir ~= "" then
		pcall(function()
			local f = extIo.open(tempDir .. "\\resistance.json", "w")
			if f then
				f:write(jsonPayload)
				f:close()
			end
		end)
	end
end

local function renderDebugOverlay(
	wattsEst: number,
	cadenceEst: number,
	slopePct: number,
	surface: string,
	targetGradePct: number,
	targetResPct: number,
	throttlePct: number,
	dt: number
): ()
	-- Extended Luau on-screen gauge bars (`loader.gauge`) when enabled
	if hudEnabled and type(extLoader) == "table" and type(extLoader.gauge) == "function" then
		pcall(extLoader.gauge, "kickr_throttle", "Kickr Throttle (" .. tostring(wattsEst) .. "W)", throttlePct / 100.0)
		pcall(extLoader.gauge, "kickr_res", string.format("Kickr Grade %+.1f%% (%s)", targetGradePct, surface), targetResPct / 100.0)
	end

	-- Periodic HUD readout line: `Watts | Cadence | Slope % | Target Resistance % | Throttle %`
	hudAccumulator += dt
	if hudEnabled and hudAccumulator >= 1.15 then
		hudAccumulator = 0.0
		local hudLine = string.format(
			"%dW | %d RPM | Slope %+.1f%% (%s) | Target Res %d%% (%+.1f%%) | Throttle %d%%",
			wattsEst,
			cadenceEst,
			slopePct,
			surface,
			targetResPct,
			targetGradePct,
			throttlePct
		)
		if type(extLoader) == "table" and type(extLoader.toast) == "function" then
			pcall(extLoader.toast, hudLine)
		else
			machine.toast(hudLine)
		end
	end
end

function step(dt: number)
	if not machine.occupied() then
		prevSpeed = 0.0
		return
	end

	-- Toggle HUD overlay (`H` key or Xbox `Y` button if `hud_toggle` control is defined on vehicle)
	local okPress, toggled = pcall(machine.pressed, "hud_toggle")
	if okPress and toggled then
		hudEnabled = not hudEnabled
		hudAccumulator = 1.15
		if type(extStore) == "table" then
			extStore.kickr_hud_enabled = hudEnabled
		end
		if not hudEnabled then
			machine.toast("Kickr HUD overlay: OFF (press H / Y to enable)")
		end
	end

	local fwdSpeed = machine.forward_speed()
	local accelMps2 = (fwdSpeed - prevSpeed) / math.max(dt, 0.005)
	prevSpeed = fwdSpeed

	local throttleVal = math.max(0.0, machine.throttle())
	local driveLoad = machine.drive_load()
	local rpm = machine.rpm()

	-- Estimate wheel-slip / mud bogging ratio [0..1] from high engine RPM + drive load vs low ground speed
	local expectedMinSpeed = math.max(0.0, (rpm - 1200.0) / 950.0)
	local slipRatio = 0.0
	if throttleVal > 0.20 and expectedMinSpeed > 1.0 and math.abs(fwdSpeed) < expectedMinSpeed * 0.65 then
		slipRatio = clamp((1.0 - math.abs(fwdSpeed) / expectedMinSpeed) * clamp(driveLoad + 0.35, 0.3, 1.0), 0.0, 1.0)
	end

	local wx, wy, wz = queryPlayerPosition()
	local rawSlope = computeSlopePct(dt, fwdSpeed, accelMps2, wx, wy, wz)
	prevPosX, prevPosY, prevPosZ = wx, wy, wz

	-- Low-pass filter slope & target trainer grade so HUD and trainer resistance don't jitter
	local alpha = 1.0 - math.exp(-dt / 0.22)
	smoothSlopePct += (rawSlope - smoothSlopePct) * alpha

	local surface, surfaceMult = detectSurface(wx, wz, slipRatio)
	local rawTargetGrade = clamp(
		smoothSlopePct + (surfaceMult - 1.0) * SURFACE_BOOST_PCT + slipRatio * 2.0,
		MIN_GRADE_PCT,
		MAX_GRADE_PCT
	)
	local gradeAlpha = 1.0 - math.exp(-dt / 0.35)
	smoothTargetGradePct += (rawTargetGrade - smoothTargetGradePct) * gradeAlpha

	local targetResPct = math.floor(
		clamp(((smoothTargetGradePct - MIN_GRADE_PCT) / (MAX_GRADE_PCT - MIN_GRADE_PCT)) * 100.0, 0.0, 100.0) + 0.5
	)
	local throttlePct = math.floor(clamp(throttleVal * 100.0, 0.0, 100.0) + 0.5)

	-- 10 Hz two-way IPC sync with Node.js Kickr Bridge
	ipcAccumulator += dt
	if ipcAccumulator >= 0.10 then
		ipcAccumulator = 0.0
		tryPollTelemetryFile()
		emitResistanceToBridge(smoothSlopePct, surface, surfaceMult, slipRatio, fwdSpeed, throttleVal)
	end

	-- Use exact bridge watts/cadence when file I/O is available, else inverse-map live PWM throttle curve
	local wattsShown = if bridgeWatts ~= nil
		then bridgeWatts
		elseif throttleVal <= 0.01 then 0
		else math.floor(DEADZONE_WATTS + math.pow(throttleVal, 1.0 / 0.88) * (FULL_THROTTLE_WATTS - DEADZONE_WATTS) + 0.5)
	local cadenceShown = if bridgeCadence ~= nil
		then bridgeCadence
		elseif throttleVal <= 0.01 then 0
		else math.floor(62 + throttleVal * 36 + 0.5)

	renderDebugOverlay(
		wattsShown,
		cadenceShown,
		smoothSlopePct,
		surface,
		smoothTargetGradePct,
		targetResPct,
		throttlePct,
		dt
	)
end
