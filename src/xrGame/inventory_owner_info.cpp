//////////////////////////////////////////////////////////////////////
// inventory_owner_info.h:	для работы с сюжетной информацией
//
//////////////////////////////////////////////////////////////////////

#include "pch_script.h"
#include "InventoryOwner.h"
#include "Actor.h"
#include "xrRazom/bridge/xrr_bridge_social.h"  // xrRazom
#include "xrRazom/server/xrr_server_hooks.h"  // xrRazom
#include "GameObject.h"
#include "xrMessages.h"
#include "ai_space.h"
#include "ai_debug.h"
#include "alife_simulator.h"
#include "alife_registry_container.h"
#include "script_game_object.h"
#include "level.h"
#include "infoportion.h"
#include "alife_registry_wrappers.h"
#include "script_callback_ex.h"
#include "game_object_space.h"

void CInventoryOwner::OnEvent(NET_Packet& P, u16 type)
{
	switch (type)
	{
	case GE_INFO_TRANSFER:
		{
			u16 id;
			shared_str info_id;
			u8 add_info;

			P.r_u16(id); //отправитель
			P.r_stringZ(info_id); //номер полученной информации
			P.r_u8(add_info); //добавление или убирание информации

			if (add_info)
				OnReceiveInfo(info_id);
			else
				OnDisableInfo(info_id);
		}
		break;
	}
}


bool CInventoryOwner::OnReceiveInfo(shared_str info_id) const
{
	VERIFY(info_id.size());
	//добавить запись в реестр
	KNOWN_INFO_VECTOR& known_info = m_known_info_registry->registry().objects();
	KNOWN_INFO_VECTOR_IT it = std::find_if(known_info.begin(), known_info.end(), CFindByIDPred(info_id));
	if (known_info.end() == it)
		known_info.push_back(/*INFO_DATA(*/info_id/*, Level().GetGameTime())*/);
	else
		return false;

#ifdef DEBUG
	if(psAI_Flags.test(aiInfoPortion))
		Msg("[%s] Received Info [%s]", Name(), *info_id);
#endif

	return true;
}
#ifdef DEBUG
void CInventoryOwner::DumpInfo() const
{
	KNOWN_INFO_VECTOR& known_info = m_known_info_registry->registry().objects();

	Msg("------------------------------------------");	
	Msg("Start KnownInfo dump for [%s]",Name());	
	KNOWN_INFO_VECTOR_IT it = known_info.begin();
	for(int i=0;it!=known_info.end();++it,++i){
		Msg("known info[%d]:%s",i,(*it).c_str());	
	}
	Msg("------------------------------------------");	

}
#endif

void CInventoryOwner::OnDisableInfo(shared_str info_id) const
{
	VERIFY(info_id.size());
	//удалить запись из реестра

#ifdef DEBUG
	if(psAI_Flags.test(aiInfoPortion))
		Msg("[%s] Disabled Info [%s]", Name(), info_id.c_str());
#endif

	KNOWN_INFO_VECTOR& known_info = m_known_info_registry->registry().objects();

	KNOWN_INFO_VECTOR_IT it = std::find_if(known_info.begin(), known_info.end(), CFindByIDPred(info_id));
	if (known_info.end() == it) return;
	known_info.erase(it);
}

void CInventoryOwner::TransferInfo(shared_str info_id, bool add_info) const
{
	VERIFY(info_id.size());
	const CObject* pThisObject = smart_cast<const CObject*>(this);
	VERIFY(pThisObject);

	// xrRazom
	if (xrr_npc_info_write_blocked(pThisObject->ID(), info_id.c_str()))
		return;
	if (xrr_squad_transfer_info(*this, info_id, add_info))
		return;

	//отправляем от нашему PDA пакет информации с номером
	NET_Packet P;
	CGameObject::u_EventGen(P, GE_INFO_TRANSFER, pThisObject->ID());
	P.w_u16(pThisObject->ID()); //отправитель
	P.w_stringZ(info_id); //сообщение
	P.w_u8(add_info ? 1 : 0); //добавить/удалить информацию
	CGameObject::u_EventSend(P);

	CInfoPortion info_portion;
	info_portion.Load(info_id);
	const bool had_info = HasInfo(info_id);
	{
		if (add_info)
			OnReceiveInfo(info_id);
		else
			OnDisableInfo(info_id);
	}

	// xrRazom: broadcast from this synchronous apply only, not from OnReceiveInfo:
	// the GE_INFO_TRANSFER replay a frame later runs outside the remote-apply guard.
	if (had_info != add_info)
		xrr_on_info_changed(pThisObject->ID(), smart_cast<const CActor*>(this) != nullptr, info_id.c_str(), add_info);
}

bool CInventoryOwner::HasInfo(shared_str info_id) const
{
	VERIFY(info_id.size());
	const KNOWN_INFO_VECTOR* known_info = m_known_info_registry->registry().objects_ptr();
	if (!known_info) return false;

	if (std::find_if(known_info->begin(), known_info->end(), CFindByIDPred(info_id)) == known_info->end())
		return false;

	return xrr_squad_has_info(object_id(), info_id.c_str()); // xrRazom
}

/*
bool CInventoryOwner::GetInfo	(shared_str info_id, INFO_DATA& info_data) const
{
	VERIFY( info_id.size() );
	const KNOWN_INFO_VECTOR* known_info = m_known_info_registry->registry().objects_ptr ();
	if(!known_info) return false;

	KNOWN_INFO_VECTOR::const_iterator it = std::find_if(known_info->begin(), known_info->end(), CFindByIDPred(info_id));
	if(known_info->end() == it)
		return false;

	info_data = *it;
	return true;
}
*/
