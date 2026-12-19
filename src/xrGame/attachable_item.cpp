////////////////////////////////////////////////////////////////////////////
//	Module 		: attachable_item.cpp
//	Created 	: 11.02.2004
//  Modified 	: 11.02.2004
//	Author		: Dmitriy Iassenev
//	Description : Attachable item
////////////////////////////////////////////////////////////////////////////

#include "stdafx.h"
#include "../xrEngine/shader_bus.h"
#include "physicsshellholder.h"
#include "attachable_item.h"
#include "inventoryowner.h"
#include "inventory.h"
#include "../xrEngine/xr_input.h"
#include "ui_base.h"
#include "../Include/xrRender/RenderVisual.h"
// xrRazom: script_attachment / NPC-held weapon tuning target support
#include "pch_script.h"
#include "Level.h"
#include "GameObject.h"
#include "script_attachment_manager.h"
#include "Weapon.h"

// xrRazom: attachable-item live tuning (dbg_adjust_attachable_item) kept in release builds
CAttachableItem*	CAttachableItem::m_dbgItem = NULL;

CPhysicsShellHolder& CAttachableItem::object() const
{
	return (item().object());
}

DLL_Pure* CAttachableItem::_construct()
{
	VERIFY(!m_item);
	m_item = smart_cast<CInventoryItem*>(this);
	VERIFY(m_item);
	return (&item().object());
}

CAttachableItem::~CAttachableItem()
{
}

void CAttachableItem::reload(LPCSTR section)
{
#ifdef DEBUG
	m_valid							= true;
#endif

	if (load_attach_position(section))
		enable(false);
}

bool CAttachableItem::load_attach_position(LPCSTR section)
{
	if (!pSettings->line_exist(section, "attach_angle_offset"))
		return false;

	Fvector angle_offset = pSettings->r_fvector3(section, "attach_angle_offset");
	Fvector position_offset = pSettings->r_fvector3(section, "attach_position_offset");
	m_offset.setHPB(VPUSH(angle_offset));
	m_offset.c = position_offset;
	m_bone_name = pSettings->r_string(section, "attach_bone_name");
	return true;
}

void CAttachableItem::OnH_A_Chield()
{
	const CInventoryOwner* inventory_owner = smart_cast<const CInventoryOwner*>(object().H_Parent());
	if (inventory_owner && inventory_owner->attached(&item()))
		object().setVisible(true);
}

void CAttachableItem::renderable_Render(IDSGraphManager* DM)
{
	const u32 bus_tag = DM->get_BusTag();
	if (const u32 bus_mask = object().renderable.bus_mask)
		DM->set_BusTag(bus_tag | (bus_mask & ShaderBus::mask_live_bits()));
	DM->add_Dynamic(object().Visual(), &object().XFORM());
	DM->set_BusTag(bus_tag);
	object().Visual()->getVisData().hom_frame = Device.dwFrame;
}

void CAttachableItem::OnH_A_Independent()
{
	enable(false);
}

void CAttachableItem::enable(bool value)
{
	if (!object().H_Parent())
	{
		m_enabled = value;
		return;
	}

	if (value && !enabled() && object().H_Parent())
	{
		CGameObject* game_object = smart_cast<CGameObject*>(object().H_Parent());
		CAttachmentOwner* owner = smart_cast<CAttachmentOwner*>(game_object);
		if (owner)
		{
			m_enabled = value;
			owner->attach(&item());
			object().setVisible(true);
		}
	}

	if (!value && enabled() && object().H_Parent())
	{
		CGameObject* game_object = smart_cast<CGameObject*>(object().H_Parent());
		CAttachmentOwner* owner = smart_cast<CAttachmentOwner*>(game_object);
		if (owner)
		{
			m_enabled = value;
			owner->detach(&item());
			object().setVisible(false);
		}
	}
}

bool CAttachableItem::can_be_attached() const
{
	if (!item().m_pInventory)
		return (false);

	if (!item().m_pInventory->IsBeltUseful())
		return (true);

	if (item().m_ItemCurrPlace.type != eItemPlaceBelt)
		return (false);

	return (true);
}

void CAttachableItem::afterAttach()
{
#ifdef DEBUG
	VERIFY(m_valid);
#endif
	object().processing_activate();
}

void CAttachableItem::afterDetach()
{
#ifdef DEBUG
	VERIFY(m_valid);
#endif
	object().processing_deactivate();
}

// xrRazom: attachable-item live tuning (dbg_adjust_attachable_item) kept in release builds
float ATT_ITEM_MOVE_CURR = 0.01f;
float ATT_ITEM_ROT_CURR = 0.1f;

float ATT_ITEM_MOVE_STEP = 0.001f;
float ATT_ITEM_ROT_STEP = 0.01f;

// xrRazom: second tuning target kind — a named script_attachment (the "xrr_mirror_prop"
// use-animation prop), stored as object id + name and re-resolved on every use so a
// detach/re-attach can never leave a dangling pointer.
u16			g_att_tune_obj_id	= u16(-1);
shared_str	g_att_tune_att_name;

script_attachment* attach_tune_target()
{
	if (g_att_tune_obj_id == u16(-1) || !g_pGameLevel)
		return NULL;
	CObject* o = Level().Objects.net_Find(g_att_tune_obj_id);
	CGameObject* go = smart_cast<CGameObject*>(o);
	return go ? go->get_attachment(*g_att_tune_att_name) : NULL;
}

// xrRazom: third tuning target kind — a CWeapon world model (e.g. binoculars
// armed on the peer avatar: placement = m_Offset from "position"/"orientation",
// not the script_attachment path).  Same id-based dangle-safe resolution.
u16			g_wpn_tune_id		= u16(-1);

CWeapon* wpn_tune_target()
{
	if (g_wpn_tune_id == u16(-1) || !g_pGameLevel)
		return NULL;
	return smart_cast<CWeapon*>(Level().Objects.net_Find(g_wpn_tune_id));
}

// xrRazom: mode and axis are sticky, set by single presses on keys a modded
// install leaves free; vanilla's held chords (LShift/LAlt + Z/X/C + arrows) all
// collide with GAMMA's own bindings.
static int	g_att_tune_axis		= 0;		// 0/1/2 = x/y/z
static bool	g_att_tune_rotate	= false;

void attach_adjust_mode_keyb(int dik)
{
	script_attachment* att = attach_tune_target();
	CWeapon* wpn = wpn_tune_target();
	if(!CAttachableItem::m_dbgItem && !att && !wpn)	return;

	const int	axis	= g_att_tune_axis;
	const bool	b_move	= !g_att_tune_rotate;

	// xrRazom: route the delta to whichever target kind is active.
	auto apply = [&](float val)
	{
		if(att)
		{
			if(b_move)
			{
				Fvector p = att->GetPosition(); p[axis] += val; att->SetPosition(p);
			}
			else
			{	// script_attachment rotation is stored in degrees
				Fvector r = att->GetRotation(); r[axis] += val * (180.f / PI); att->SetRotation(r);
			}
		}
		else if(wpn)
		{	// decompose the live offset matrix, nudge, rebuild via the public
			// setters (they take degrees); tune whichever mode is displayed now
			const bool strapped = wpn->strapped_mode();
			Fmatrix m = strapped ? wpn->get_mStrapOffset() : wpn->get_mOffset();
			Fvector pos = m.c;
			Fvector hpb; m.getHPB(hpb);
			if(b_move)	pos[axis] += val;
			else		hpb[axis] += val;
			hpb.mul(180.f / PI);
			if(strapped)	wpn->set_mStrapOffset(pos, hpb);
			else			wpn->set_mOffset(pos, hpb);
		}
		else
		{
			if(b_move)	CAttachableItem::mov(axis, val);
			else		CAttachableItem::rot(axis, val);
		}
	};

	switch(dik)
	{
	case DIK_NUMPAD7:	g_att_tune_axis = 0;						break;
	case DIK_NUMPAD8:	g_att_tune_axis = 1;						break;
	case DIK_NUMPAD9:	g_att_tune_axis = 2;						break;
	case DIK_NUMPAD6:	g_att_tune_rotate = !g_att_tune_rotate;	break;
	case DIK_INSERT:	apply(b_move ? -ATT_ITEM_MOVE_CURR : -ATT_ITEM_ROT_CURR);	break;
	case DIK_DELETE:	apply(b_move ?  ATT_ITEM_MOVE_CURR :  ATT_ITEM_ROT_CURR);	break;
	case DIK_PRIOR:
		{
			if(b_move)
				ATT_ITEM_MOVE_CURR +=ATT_ITEM_MOVE_STEP;
			else
				ATT_ITEM_ROT_CURR +=ATT_ITEM_ROT_STEP;
		}break;
	case DIK_END:
		{	// never down to zero or below, which would silently flip the nudge keys
			if(b_move)
				ATT_ITEM_MOVE_CURR = _max(ATT_ITEM_MOVE_CURR - ATT_ITEM_MOVE_STEP, ATT_ITEM_MOVE_STEP);
			else
				ATT_ITEM_ROT_CURR = _max(ATT_ITEM_ROT_CURR - ATT_ITEM_ROT_STEP, ATT_ITEM_ROT_STEP);
		}break;
	};
}

void attach_draw_adjust_mode()
{
	script_attachment* att = attach_tune_target();
	CWeapon* wpn = wpn_tune_target();
	if(!CAttachableItem::m_dbgItem && !att && !wpn)	return;

	string1024 _text;

	CGameFont* F		= UI().Font().pFontDI;
	F->SetAligment		(CGameFont::alCenter);
	F->OutSetI			(0.f,-0.8f);
	F->SetColor			(0xffffffff);
	if(att)
		xr_sprintf(_text, "Adjusting script attachment [%s] on object id [%u]", att->GetName(), (unsigned)g_att_tune_obj_id);
	else if(wpn)
		xr_sprintf(_text, "Adjusting weapon world offset [%s]%s", wpn->cNameSect().c_str(), wpn->strapped_mode() ? " (STRAPPED)" : "");
	else
		xr_sprintf(_text, "Adjusting attachable item [%s]", CAttachableItem::m_dbgItem->object().cNameSect().c_str());
	F->OutNext			(_text);
	xr_sprintf(_text, "mode [%s]  axis [%c]  move step [%3.3f]  rotate step [%3.3f]",
		g_att_tune_rotate ? "ROTATE" : "MOVE", "XYZ"[g_att_tune_axis], ATT_ITEM_MOVE_CURR, ATT_ITEM_ROT_CURR);
	F->OutNext			(_text);

	F->OutNext			("NUM7 / NUM8 / NUM9 - axis X / Y / Z.  NUM6 - move <-> rotate");
	F->OutNext			("INS / DEL - nudge - / +.  PgUp / End - step up / down");
	F->OutSkip			();

	if(att)
	{
		Fvector _pos = att->GetPosition();
		xr_sprintf(_text, "attach_position_offset / xrr_hand_offset_pos IS [%3.3f][%3.3f][%3.3f]", _pos.x, _pos.y, _pos.z);
		F->OutNext		(_text);

		Fvector _deg = att->GetRotation();
		xr_sprintf(_text, "xrr_hand_offset_rot (deg) IS [%3.3f][%3.3f][%3.3f]", _deg.x, _deg.y, _deg.z);
		F->OutNext		(_text);
		xr_sprintf(_text, "attach_angle_offset (rad) IS [%3.3f][%3.3f][%3.3f]", _deg.x * (PI / 180.f), _deg.y * (PI / 180.f), _deg.z * (PI / 180.f));
		F->OutNext		(_text);
	}
	else if(wpn)
	{
		const bool strapped = wpn->strapped_mode();
		Fmatrix m = strapped ? wpn->get_mStrapOffset() : wpn->get_mOffset();
		Fvector hpb; m.getHPB(hpb);
		xr_sprintf(_text, "%s IS [%3.3f][%3.3f][%3.3f]", strapped ? "strap_position" : "position", m.c.x, m.c.y, m.c.z);
		F->OutNext		(_text);
		xr_sprintf(_text, "%s (deg) IS [%3.3f][%3.3f][%3.3f]", strapped ? "strap_orientation" : "orientation", hpb.x * (180.f / PI), hpb.y * (180.f / PI), hpb.z * (180.f / PI));
		F->OutNext		(_text);
	}
	else
	{
		Fvector _pos = CAttachableItem::get_pos_offset();
		xr_sprintf(_text, "attach_position_offset IS [%3.3f][%3.3f][%3.3f]", _pos.x, _pos.y, _pos.z);
		F->OutNext		(_text);

		Fvector _ang = CAttachableItem::get_angle_offset();
		xr_sprintf(_text, "attach_angle_offset IS [%3.3f][%3.3f][%3.3f]", _ang.x, _ang.y, _ang.z);
		F->OutNext		(_text);
		// xrRazom: a peer avatar's held device reads its rotation in degrees
		xr_sprintf(_text, "xrr_hand_offset_rot (deg) IS [%3.3f][%3.3f][%3.3f]", _ang.x * (180.f / PI), _ang.y * (180.f / PI), _ang.z * (180.f / PI));
		F->OutNext		(_text);
	}
}
