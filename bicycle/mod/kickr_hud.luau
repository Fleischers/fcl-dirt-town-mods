--!strict
-- 3D Handlebar Telemetry Cluster (`render` context) for Kickr Core 2 Trainer Buggy.
-- Animates 5 lit power/throttle LED bars (`hud_bar_0`..`hud_bar_4`) and a live inclinometer
-- slope needle (`hud_needle`) right on the handlebars!

local bars = {}
for i = 0, 4 do
	bars[i + 1] = machine.part("hud_bar_" .. tostring(i))
end
local needle = machine.part("hud_needle")

local smoothThr = 0.0
local smoothPitch = 0.0

function render(dt: number)
	local thr = math.clamp(math.abs(machine.throttle()), 0.0, 1.0)
	local k = 1.0 - math.exp(-dt / 0.09)
	smoothThr += (thr - smoothThr) * k

	for i = 1, 5 do
		local threshold = (i - 1) * 0.20 + 0.03
		bars[i]:turn(if smoothThr >= threshold then 0 else 180)
	end

	local okPitch, pitchDeg = pcall(machine.joint, "pitch_sensor")
	local targetDeg = if okPitch and type(pitchDeg) == "number" then -pitchDeg else 0.0
	smoothPitch += (targetDeg - smoothPitch) * k
	needle:turn(math.clamp(smoothPitch * 3.0, -90.0, 90.0))
end
