////////////////////////////////////////////////////////////////////////////
//	Module 		: stalker_torso_animation.cpp
//	Created 	: 19.11.2004
//  Modified 	: 19.11.2004
//	Author		: Dmitriy Iassenev
//	Description : Torso animations for monster "Stalker"
////////////////////////////////////////////////////////////////////////////

#include "stdafx.h"
#include "stalker_animation_manager.h"
#include "ai/stalker/ai_stalker.h"
#include "inventory.h"
#include "InventoryOwner.h"
#include "weapon.h"
#include "missile.h"
#include "object_handler_space.h"
#include "object_handler_planner.h"
#include "stalker_movement_manager_smart_cover.h"
#include "entitycondition.h"
#include "stalker_animation_data.h"
#include "stalker_animation_manager_impl.h"
#include <cstring>

const u32 need_look_back_time_interval = 2000;

// NPC relaxed standing idle source (cvar npc_relaxed_idle_mode): 0 vanilla player pose, 1 own idle_0, 2 per-NPC spread across the authored variants
int g_npc_relaxed_idle_mode = 0;

static u32 relaxed_idle_index(u16 id, u32 count)
{
	switch (g_npc_relaxed_idle_mode)
	{
	case 1:  return 0;
	case 2:  return count ? (id % count) : 0;
	default: return count > 1 ? 1 : 0;
	}
}

// xrRazom: whether an NPC can hold this at all. A model has sets for eleven kinds of items, and not every set is
// full, while configs give items of the player numbers of their own: 13 for the binoculars and knives of GAMMA.
static bool holds(const xr_vector<CStalkerAnimationState>& states, u32 body_state, u32 slot, const CAI_Stalker& stalker)
{
	const auto& sets = states[body_state].m_torso.A;
	if (slot < sets.size() && !sets[slot].A[6].A.empty() && (body_state != MonsterSpace::eBodyStateStand || !sets[slot].A[9].A.empty()))
		return true;
	static xr_unordered_flat_set<u32> told;
	if (told.insert(body_state << 16 | slot).second)
	{
		CInventoryItem* item = stalker.inventory().ActiveItem();
		Msg("! [%s] has no animations to hold [%s]: slot %u, body state %u", stalker.cName().c_str(),
			item ? item->object().cNameSect().c_str() : "", slot, body_state);
	}
	return false;
}

MotionID CStalkerAnimationManager::aim_animation(const u32& slot, const xr_vector<CAniVector>& animation,
                                                 const u32& index) const
{
	if (!m_special_danger_move)
		return (animation[6].A[index]);

	if (slot != 2)
		return (animation[6].A[index]);

	if (animation[6].A.size() < 7)
	{
		//Alundaio: No need for message as many npcs have special danger move and very few don't
#ifdef DEBUG
		Msg							(
			"! cannot find special danger animations for object with visual %s",
			object().cNameVisual().c_str()
		);
#endif
		//-Alundaio
		return (animation[6].A[index]);
	}

	switch (index)
	{
	case 0: return (animation[6].A[4]);
	case 2: return (animation[6].A[5]);
	case 3: return (animation[6].A[6]);
	default: NODEFAULT;
	}

#ifdef DEBUG
	return							(MotionID());
#endif // DEBUG
}

void CStalkerAnimationManager::torso_play_callback(CBlend* blend)
{
	CAI_Stalker* object = (CAI_Stalker*)blend->CallbackParam;
	VERIFY(object);

	CStalkerAnimationManager& animation = object->animation();
	CStalkerAnimationPair& pair = animation.torso();
	pair.on_animation_end();

	if (animation.m_looking_back)
	{
		animation.m_change_direction_time = Device.dwTimeGlobal + need_look_back_time_interval;
		animation.m_looking_back = 0;
	}
}

MotionID CStalkerAnimationManager::no_object_animation(const EBodyState& body_state) const
{
	const CAI_Stalker& stalker = object();
	const stalker_movement_manager_smart_cover& movement = stalker.movement();
	const xr_vector<CAniVector>& animation = m_data_storage->m_part_animations.A[body_state].m_torso.A[0].A;

	if (eMentalStateFree == movement.mental_state())
	{
		VERIFY3(
			eBodyStateStand == movement.body_state(),
			"Cannot run FREE animations, when body state is not stand!",
			*stalker.cName()
		);

		if (standing())
			return (animation[9].A[relaxed_idle_index(object().ID(), (u32)animation[9].A.size())]);

		return (animation[7 + movement.movement_type()].A[1]);
	}

	if (standing())
		return (aim_animation(0, animation, 0));

	if (eMovementTypeWalk == movement.movement_type())
		return (aim_animation(0, animation, 2));

	VERIFY(eMovementTypeRun == movement.movement_type());
	return (aim_animation(0, animation, 3));
}

MotionID CStalkerAnimationManager::unknown_object_animation(u32 slot, const EBodyState& body_state) const
{
	// animation shortcuts
	typedef CStalkerAnimationState STATE;
	const xr_vector<STATE>& part_animations = m_data_storage->m_part_animations.A;
	const xr_vector<CAniVector>& animation = part_animations[body_state].m_torso.A[slot].A;
	const xr_vector<CAniVector>& animation_stand = part_animations[eBodyStateStand].m_torso.A[slot].A;

	// stalker shortcuts
	const CAI_Stalker& stalker = object();
	const stalker_movement_manager_smart_cover& movement = stalker.movement();
	// xrRazom: a mirror's state is the STALKER_PLANNER_EDGE override; u32(-1) matches no
	// case and falls through to the mental-state base pose.
	u32 id = mirror_planner_state();

	switch (id)
	{
	case ObjectHandlerSpace::eWorldOperatorFire1:
	case ObjectHandlerSpace::eWorldOperatorFire2:
	case ObjectHandlerSpace::eWorldOperatorAim1:
	case ObjectHandlerSpace::eWorldOperatorAim2:
	case ObjectHandlerSpace::eWorldOperatorAimingReady1:
	case ObjectHandlerSpace::eWorldOperatorAimingReady2:
	case ObjectHandlerSpace::eWorldOperatorQueueWait1:
	case ObjectHandlerSpace::eWorldOperatorQueueWait2:
		{
			if (standing())
				return (aim_animation(slot, animation, 0));

			if (eMovementTypeWalk == movement.movement_type())
			{
				if ((body_state == eBodyStateStand) && (slot == 2) && need_look_back())
					return (animation[13 + m_looking_back - 1].A[1]);
				else
					return (aim_animation(slot, animation, 0));
			}

			if ((body_state == eBodyStateStand) && (slot == 2) && need_look_back())
				return (animation[13 + m_looking_back - 1].A[0]);

			VERIFY(eMovementTypeRun == movement.movement_type());
			return (aim_animation(slot, animation, 3));
		}

	case ObjectHandlerSpace::eWorldOperatorStrapping:
		return (animation_stand[11].A[0]);
	case ObjectHandlerSpace::eWorldOperatorUnstrapping:
		return (animation_stand[12].A[0]);
	case ObjectHandlerSpace::eWorldOperatorStrapping2Idle:
		return (animation_stand[11].A[1]);
	case ObjectHandlerSpace::eWorldOperatorUnstrapping2Idle:
		return (animation_stand[12].A[1]);
	}

	if (eMentalStateFree == movement.mental_state())
	{
		VERIFY3(
			eBodyStateStand == movement.body_state(),
			"Cannot run FREE animation when body state is not stand!",
			*object().cName()
		);

		if (standing())
			return (animation[9].A[relaxed_idle_index(object().ID(), (u32)animation[9].A.size())]);

		return (animation[7 + movement.movement_type()].A[1]);
	}

	if (standing())
		return (aim_animation(slot, animation, 0));

	if (eMovementTypeWalk == movement.movement_type())
		return (aim_animation(slot, animation, 2));

	VERIFY(eMovementTypeRun == movement.movement_type());

	if (eBodyStateStand == movement.body_state())
		return (aim_animation(slot, animation, 3));

	return (aim_animation(slot, animation, 3));
}

MotionID CStalkerAnimationManager::weapon_animation(u32 slot, const EBodyState& body_state)
{
	const xr_vector<CAniVector>& animation = m_data_storage->m_part_animations.A[body_state].m_torso.A[slot].A;

	//Alun: Fix stalker sprint
	if (eMentalStatePanic == object().movement().mental_state() && eMovementTypeRun == object()
	                                                                                   .movement().movement_type() &&
		body_state == eBodyStateStand && !fis_zero(
			object().movement().speed(object().character_physics_support()->movement())))
	{
		return (animation[15].A[0]);
	}

	switch (m_weapon->GetState())
	{
	case CWeapon::eReload:
		{
			switch (m_weapon->GetReloadState())
			{
			case CWeapon::eSubstateReloadBegin:
				return (animation[4].A[0]);
			case CWeapon::eSubstateReloadInProcess:
				return (animation[4].A[1]);
			case CWeapon::eSubstateReloadEnd:
				return (animation[4].A[2]);
			case CWeapon::eSubstateReloadUnjam:
				return (animation[4].A[2]);

			default: NODEFAULT;
			}
#ifdef DEBUG
			return					(animation[4].A[0]);
#endif
		}
	case CWeapon::eShowing:
		return (torso().select(animation[0].A));
	case CWeapon::eHiding:
		return (torso().select(animation[3].A));
	case CWeapon::eHidden:
		return (no_object_animation(body_state));
	case CWeapon::eFire:
	case CWeapon::eFire2:
		{
			CAI_Stalker& stalker = object();
			stalker_movement_manager_smart_cover& movement = stalker.movement();
			if (standing())
				return (animation[1].A[0]);

			if (eMovementTypeWalk == movement.movement_type())
			{
				if ((body_state == eBodyStateStand) && (slot == 2) && need_look_back())
					return (animation[13 + m_looking_back - 1].A[1/**1/**/]);
				else
					return (animation[1].A[0/**2/**/]);
			}

			if ((body_state == eBodyStateStand) && (slot == 2) && need_look_back())
				return (animation[13 + m_looking_back - 1].A[0]);

			VERIFY(eMovementTypeRun == movement.movement_type());
			return (animation[1].A[3]);
		}
	}

	return (unknown_object_animation(slot, body_state));
}

MotionID CStalkerAnimationManager::missile_animation(u32 slot, const EBodyState& body_state)
{
	VERIFY(m_missile);

	//	if (body_state == eBodyStateCrouch)
	//		slot						= 0;

	const xr_vector<CAniVector>& animation = m_data_storage->m_part_animations.A[body_state].m_torso.A[slot].A;
	//	const xr_vector<CAniVector>		&animation = m_data_storage->m_part_animations.A[eBodyStateStand].m_torso.A[slot].A;

	switch (m_missile->GetState())
	{
	case CMissile::eShowing:
		{
#ifdef DEBUG
			if (animation[0].A.empty()) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			return (torso().select(animation[0].A));
		}
	case CMissile::eHiding:
		{
#ifdef DEBUG
			if (animation[3].A.empty()) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			return (torso().select(animation[3].A));
		}
	case CMissile::eThrowStart:
		{
			//			Msg						("CMissile::eThrowStart");
#ifdef DEBUG
			if (animation[1].A.empty()) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			return (animation[1].A[0]);
		}
	case CMissile::eReady:
		{
			//			Msg						("CMissile::eReady");
#ifdef DEBUG
			if (animation[1].A.size() < 2) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			return (animation[1].A[1]);
		}
	case CMissile::eThrow:
		{
			//			Msg						("CMissile::eThrow");
#ifdef DEBUG
			if (animation[1].A.size() < 3) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			return (animation[1].A[2]);
		}
	case CMissile::eThrowEnd:
		{
#ifdef DEBUG
			if (animation[6].A.empty()) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			//			Msg						("CMissile::eThrowEnd");
			return (animation[6].A[0]);
		}
	case CMissile::eBore:
		{
#ifdef DEBUG
			if (animation[1].A.size() < 2) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			return (animation[1].A[1]);
		}
	case CMissile::eHidden:
		{
#ifdef DEBUG
			if (animation[6].A.empty()) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			return (animation[6].A[0]);
		}
	case CMissile::eIdle:
	default:
		{
			CAI_Stalker& stalker = object();
			stalker_movement_manager_smart_cover& movement = stalker.movement();
			if (standing())
			{
#ifdef DEBUG
				if (animation[6].A.empty()) {
					Msg				("! visual %s", object().cNameVisual().c_str());
				}
#endif // #ifdef DEBUG
				return (animation[6].A[0]);
			}

			if (eMovementTypeWalk == movement.movement_type())
			{
#ifdef DEBUG
				if (animation[6].A.size() < 3) {
					Msg				("! visual %s", object().cNameVisual().c_str());
				}
#endif // #ifdef DEBUG
				return (animation[6].A[2]);
			}

#ifdef DEBUG
			if (animation[6].A.size() < 4) {
				Msg					("! visual %s", object().cNameVisual().c_str());
			}
#endif // #ifdef DEBUG
			return (animation[6].A[3]);
		}
	}
}

MotionID CStalkerAnimationManager::assign_torso_animation()
{
	if (m_torso_override.valid())
		return m_torso_override;

	EBodyState body_state = this->body_state();

	if (!object().inventory().ActiveItem())
		return (no_object_animation(body_state));

	fill_object_info();
	if (!holds(m_data_storage->m_part_animations.A, body_state, object_slot(), object()))
		return (no_object_animation(body_state));

	if (m_weapon)
	{
		const bool is_strapped = strapped();

		if (!is_strapped)
			return (weapon_animation(object_slot(), body_state));

		return (no_object_animation(body_state));
	}

	if (m_missile)
		return (missile_animation(object_slot(), body_state));

	return (unknown_object_animation(object_slot(), body_state));
}
