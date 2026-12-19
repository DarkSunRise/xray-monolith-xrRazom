local function pbr_grass(lvl)
	local m = _G and _G["pbr_grass_" .. lvl]
	return m ~= nil and m.enabled == true
end

local function textures(shader, t_base, waves)
	local lvl = shader:dx10Options():getLevel()
	if pbr_grass(lvl) then
		local t = "levels\\" .. lvl .. "\\" .. t_base
		shader:dx10texture("s_base",	t)
		shader:dx10texture("s_bump",	t .. "_bump")
		shader:dx10texture("s_bumpX",	t .. "_bump#")
	else
		shader:dx10texture("s_base",	t_base)
		shader:dx10texture("s_bump",	"levels\\" .. lvl .. "\\" .. t_base .. "_bump")
		shader:dx10texture("s_bumpX",	t_base .. "_bump#")
	end

	if waves then
		shader:dx10texture("s_waves",	"fx\\wind_wave")
	end

	shader:dx10sampler("smp_base")
	shader:dx10sampler("smp_linear")
	shader:dx10sampler("smp_linear2")
end

function normal	(shader, t_base, t_second, t_detail)
	shader:begin	("deffer_detail_w_flat","deffer_intancing_grass")
	: fog (false)
	shader:dx10stencil	( 	true, cmp_func.always,
							255 , 127,
							stencil_op.keep, stencil_op.replace, stencil_op.keep)
	shader:dx10stencil_ref	(1)
	shader:dx10cullmode	(1)
	textures(shader, t_base, true)
end

function normal_lod	(shader, t_base, t_second, t_detail)
	shader:begin	("deffer_detail_s_flat","deffer_intancing_grass")
	: fog (false)
	shader:dx10stencil	( 	true, cmp_func.always,
							255 , 127,
							stencil_op.keep, stencil_op.replace, stencil_op.keep)
	shader:dx10stencil_ref	(1)
	shader:dx10cullmode	(1)
	textures(shader, t_base, false)
end
