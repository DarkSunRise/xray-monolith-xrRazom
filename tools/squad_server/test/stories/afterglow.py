"""The whole Operation Afterglow for a loner: Degtyarev on Zaton, Jupiter and in Pripyat, Strelok and his people, and
the ending where nobody has to fight. Needs the world of 33 maps and somebody who has walked Mortal Sin."""
COMPANION = "dialogs_lostzone.set_stalker_living_legend_as_companion(db.actor, s3_partner)"


def told(info, seconds=60):
    """The zones that lead this story on answer with a mark of their own."""
    wait_for(lambda: first.lua(f"db.actor:has_info('{info}')") == "true", info, seconds)


lab.gather()
walk = Walk(lab, first)
walk.go("esc_m_trader")
walk.talk("esc_m_trader", ("operation_afterglow", "operation_afterglow_stalker"),
          ("xr_effects.lttz_oa_give_decryption_radio(db.actor, s3_partner)",
           "dialogs_lostzone.give_task_lttz_oa_encrypted_transmission()"))
walk.task("lttz_oa_encrypted_transmission", "zat_b100")
walk.go("zat_b100")
walk.enter("zat_b100_heli_2_cat")
told("encrypted_transmission_done")
walk.task("lttz_oa_encrypted_transmission stage 1", "army_degtyarev")
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_transmission",),
          (COMPANION, "dialogs_lostzone.set_degtyarev_taskforce_squad_as_companion(db.actor, s3_partner)"))
walk.task("lttz_oa_rally_point")
walk.beat("isg_guard_squad")
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_rally_point_middle",))
walk.beat("isg_recon_squad")
walk.task("lttz_oa_rally_point", "degtyarev")
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_rally_point",))
walk.give("zat_b40_sarge_pda")
walk.talk("army_degtyarev", ("degtyarev_rally_point_pda", "isg_entered_the_zone"),
          ("xr_effects.lttz_ll_take_zat_b40_sarge_pda(db.actor, s3_partner)",))
walk.task("lttz_oa_report", "esc_m_trader")
walk.go("esc_m_trader")
walk.talk("esc_m_trader", ("operation_afterglow_transmission_report_secret", "operation_afterglow_transmission_report"))
# Jupiter: the case, the spy, the lost unit.
walk.go("jup_a6")
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_further_cooperation_special_delivery",),
          ("dialogs_lostzone.set_impending_doom_timer(db.actor, s3_partner)",))
walk.task("lttz_oa_special_delivery", "army_lt_jup")
walk.has("special_delivery_case")
walk.go("army_lt_jup")
walk.talk("army_lt_jup", ("army_lt_jup_take_case", "army_lt_jup_special_delivery"))
wait_for(lambda: first.lua("db.actor:object('special_delivery_case') == nil") == "true", "the case to be handed over", 20)
walk.task("lttz_oa_special_delivery", "army_degtyarev")
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_further_cooperation_good_reward",
                             "degtyarev_further_cooperation_undercover_agent"))
walk.task("lttz_oa_undercover_agent", "army_isg_spy")
walk.go("army_isg_spy")
walk.talk("army_isg_spy", ("undercover_agent_good_password", "undercover_agent_convo",
                           "degtyarev_further_cooperation_undercover_agent_good"),
          ("xr_effects.lttz_oa_give_army_isg_spy_pendrive(db.actor, s3_partner)",))
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_further_cooperation_undercover_agent_good_reward",
                             "degtyarev_further_cooperation_search_unit"),
          ("xr_effects.lttz_oa_take_army_isg_spy_pendrive(db.actor, s3_partner)",
           "dialogs_lostzone.set_impending_doom_timer(db.actor, s3_partner)", COMPANION))
walk.task("lttz_oa_search_unit")
walk.go("jup_b8_smart_terrain")
walk.beat("isg_jupiter_factory_squad")
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_further_cooperation_search_unit_middle",))
walk.pick_up("jupiter_documents")
walk.task("lttz_oa_search_unit", "army_degtyarev")
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_further_cooperation_final", "operation_afterglow_jupiter_final"),
          ("xr_effects.lttz_oa_take_jupiter_documents(db.actor, s3_partner)",))
# Pripyat: Strelok on the roof and his two friends.
walk.go("pri_a16")
walk.task("lttz_oa_strelok", seconds=90)  # his message comes four game minutes later
walk.beat("pri_a17_monolith_assault_squad")
walk.task("lttz_oa_strelok", "strelok")
walk.go("lost_stalker_strelok")
walk.talk("lost_stalker_strelok", ("pri_a17_strelok_dialogue",))
walk.escort("lost_stalker_strelok", "pri_a16_strelok_reached", 240)
walk.go("lost_stalker_strelok")
walk.talk("lost_stalker_strelok", ("pri_a16_strelok_dialogue",))
walk.go("pri_a25_smart_terrain")
walk.task("lttz_oa_rogue", "stalker_rogue")
walk.go("stalker_rogue")
walk.talk("stalker_rogue", ("stalker_rogue_dialog_oa_help_psycho",))
walk.give("drug_psy_blockade")
told("actor_has_psy_block")
walk.talk("stalker_rogue", ("pri_a18_rogue_healed", "pri_a18_rogue_healed_go"),
          ("xr_effects.lttz_oa_take_drug_psy_blockade(db.actor, s3_partner)",))
walk.enter("pri_a28_sr_big")
walk.task("lttz_oa_stitch")
walk.beat("pri_a28_zombie_wave1")
walk.beat("pri_a28_zombie_wave2")
walk.task("lttz_oa_stitch", "stalker_stitch")
walk.go("stalker_stitch")
walk.talk("stalker_stitch", ("stalker_stitch_dialog_oa",))
walk.escort("stalker_stitch", "pri_a28_stitch_inside", 300)
walk.escort("stalker_rogue", "pri_a18_rogue_inside", 300)
walk.go("lost_stalker_strelok")
walk.talk("stalker_stitch", ("pri_a28_stitch_reached",))
walk.talk("stalker_rogue", ("pri_a18_rogue_reached",))
walk.go("lost_stalker_strelok")
walk.talk("lost_stalker_strelok", ("pri_a16_strelok_dialogue_team",))
# Degtyarev and Strelok agree.
walk.go("pri_b35_mercs")
walk.task("lttz_oa_loose_ends", "army_degtyarev", 90)
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_finale_best_outcome", "degtyarev_finale_dialogue",
                             "degtyarev_finale_negotiate_choice"))
walk.go("lost_stalker_strelok")
walk.talk("lost_stalker_strelok", ("strelok_choice_full_team", "strelok_choice_negotiate", "strelok_finale_dialogue"),
          (COMPANION,))
for friend in ("stalker_rogue", "stalker_stitch"):
    walk.go(friend)
    walk.talk(friend, (friend + "_dialog_oa_join",), (COMPANION,))
walk.enter("pri_b35_sr_mercs")
told("pripyat_isg_threat")
walk.beat("isg_pripyat_squad")
walk.task("lttz_oa_loose_ends", "army_degtyarev")
walk.go("army_degtyarev")
walk.talk("army_degtyarev", ("degtyarev_finale_negotiator_dialogue",))
walk.task("lttz_oa_loose_ends", "strelok")
walk.go("lost_stalker_strelok")
walk.talk("lost_stalker_strelok", ("strelok_finale_negotiator_dialogue",))
told("operation_afterglow_complete")
wait_for(lambda: not any(one.startswith("lttz_oa_") for one in walk.journal()), "the end of the story", 30)
print("Operation Afterglow is over", flush=True)
