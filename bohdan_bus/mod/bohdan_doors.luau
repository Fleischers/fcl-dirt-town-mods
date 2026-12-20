--!strict
-- Bohdan A092 pneumatic curbside passenger doors (front + rear).
-- Press O (or gamepad Y) to smoothly swing both doors outward or close them.
local frontRam = machine.ram("door_front_ram")
local rearRam = machine.ram("door_rear_ram")
local open = machine.joint("door_front_hinge") > 5

function step(dt: number)
	if machine.pressed("doors") then
		open = not open
		machine.toast(if open then "Doors open" else "Doors closed")
	end

	local fAng = machine.joint("door_front_hinge")
	local rAng = machine.joint("door_rear_hinge")
	if open then
		frontRam:ask(if fAng < 84 then 1 else 0, 1)
		rearRam:ask(if rAng < 84 then 1 else 0, 1)
	else
		frontRam:ask(if fAng > 0.6 then -1 else 0, 1)
		rearRam:ask(if rAng > 0.6 then -1 else 0, 1)
	end
end
