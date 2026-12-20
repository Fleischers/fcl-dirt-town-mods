--!strict
-- Nova Poshta Mercedes-Benz Sprinter T1N rear double cargo doors.
-- Press O (or gamepad Y) to smoothly swing both rear doors outward (~135 deg) or close them.
local leftRam = machine.ram("door_rear_l_ram")
local rightRam = machine.ram("door_rear_r_ram")
local open = machine.joint("door_rear_l_hinge") > 5

function step(dt: number)
	if machine.pressed("doors") then
		open = not open
		machine.toast(if open then "Cargo doors open" else "Cargo doors closed")
	end

	local lAng = machine.joint("door_rear_l_hinge")
	local rAng = machine.joint("door_rear_r_hinge")
	if open then
		leftRam:ask(if lAng < 133.5 then 1 else 0, 1)
		rightRam:ask(if rAng < 133.5 then 1 else 0, 1)
	else
		leftRam:ask(if lAng > 0.6 then -1 else 0, 1)
		rightRam:ask(if rAng > 0.6 then -1 else 0, 1)
	end
end
