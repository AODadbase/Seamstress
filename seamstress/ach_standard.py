"""成就难度标准 v1（主线 3 第 ① 期；规格 seamstress-design/achv-expand/SPEC.md v2，skill seamstress-achv-skill）。

纯数据 + 几个分类函数，由 achgen.Catalog 在建目录时套用：
- 档位标准：按「在它自己的范围里（全部对局 / 该模式 / 组排局 / 该英雄）预计多少局拿到」分档：
  白银 ≤ 30 局；黄金 31–300；棱彩 301–3,000；> 3,000 = 长期目标（`beyond`）。
- 档位不符的只改**档位标签**（下面三张表），**不改门槛、不改 id**；原档位留在 `rarity0`，
  名人堂 `f:<族>:<档>` 条件按 `rarity0` 解析（不因改标签悄悄换了指向的成就）。
- `BEYOND`：长期目标，保留原 id / 门槛 / 档位（George 2026-12-18）；名人堂条件不得单独引用（fame_catalog.check）。
- 新手首档 `FIRST_TIERS`：给常用族加一个更低的新档（新 id），让前 3 局 ≥ 3 项、前 10 局 ≥ 10 项。
- 每条成就加 `mode`（general / ranked / aram / party）、`sub`、`stateless`（只靠这一局就能判定，云端 1.5 步用）。

表是用估算模型（seamstress-design/achv-expand/est_model.py）算出来的，没有真实触发数据；
校准后只改这里的表。改动由 PM 批准。
"""
from __future__ import annotations

from . import ach_expand as _X
from . import ach_expand2 as _X2
from . import ach_expand3 as _X3

V = 2                         # 存档里 data["std"]：老存档升级时补记新手首档只做一次（postgame.HallOfFame）；
                              # 2 = ④a 给「打 N 局大乱斗」族加了首档 aram_games_3，老存档再补记一次

SIL, GLD, PRM = "silver", "gold", "prism"
BANDS = ((30, SIL), (300, GLD), (3000, PRM))      # 范围内预计局数上限 → 档位；超过最后一档 = beyond


def band_of(games: float) -> str:
    """预计局数 → 档位（> 3,000 → "beyond"）。"""
    for top, tier in BANDS:
        if games <= top:
            return tier
    return "beyond"


# 改标成白银（2 条）
_TO_SILVER = frozenset("""
coin_bets_50 coin_won_10
""".split())

# 改标成黄金（441 条）
_TO_GOLD = frozenset("""
aces_10 ach_found_100 alive_5 aram_100 aram_50 arena_300 assists_500 barons_10 bulwark_10 cc_3600 ccgame_10
champs_20 champs_50 cm_open_1 cm_open_5 cm_tag_assassin_5 cm_tag_fighter_5 cm_tag_mage_5 cm_tag_marksman_5
cm_tag_support_5 cm_tag_tank_5 coin_allin coin_bets_200 coin_bust coin_gain_500 coin_peak_1000 coin_perfect
coin_refund_10 coin_won_50 comebacks_1 csmin_10 deathless_3 deaths_500 dmg_1m double_100 dsteal_1 elders_1
fame_duel_1 fb_5 fbv_10 feeds_10 flash_100 fr_aff_60 fr_count_3 fr_games_50 fr_lstreak_5 fr_squad_1 fr_streak_5
fr_wins_25 games_100 games_50 gold_1m heal_500k heralds_10 hidden_10 hidden_20 hteam_200k hx_beginners_luck
hx_blitzed hx_cs_66 hx_date_kd hx_do_no_harm hx_exact_gold hx_give_take hx_lunch hx_midnight_tarot hx_net_zero
hx_punching_bag hx_revenge hx_stairs hx_sunrise hx_you_again inhib_10 invade_100 kills_500 kp_20 loan_clean_1
loan_max long_10 losses_50 lvl18_10 magic_1m medic_10 mitig_1m mvp_10 night_10 objdmg_1m party_50 pg_aces_50
pg_assists_1000 pg_assists_5000 pg_barons_25 pg_comebacks_3 pg_days_20 pg_dmg_10m pg_drakes_100 pg_duo_50
pg_duo_w_25 pg_fb_25 pg_five_25 pg_five_5 pg_five_w_15 pg_five_w_3 pg_heal_1m pg_kills_2500 pg_mvp_50 pg_night_5
pg_pentas_1 pg_pentas_3 pg_quad_10 pg_quadras_10 pg_stomps_15 pg_stomps_3 pg_towers_150 pg_trio_10 pg_trio_50
pg_trio_w_25 pg_trio_w_5 pg_weekend_50 phys_1m pm_aram_five_1 pm_aram_trio_1 pm_arena_duo_1 pm_kiwi_duo_1
pm_kiwi_five_1 pm_kiwi_trio_1 pm_swift_duo_1 pm_swift_five_1 pm_swift_trio_1 pm_urf_duo_1 ptc_pdmg_25 ptc_pfarm_25
ptc_pfun_25 ptc_plife_25 ptc_pmode_25 ptc_pobj_25 ptitles_10 pts_ace_6_duo pts_all_in_lost_five pts_all_in_lost_trio
pts_always_together_duo pts_assist_kings_five pts_assist_kings_trio pts_baron_party_five pts_baron_party_trio
pts_blind_party_five pts_blind_party_trio pts_bloodbath_five pts_bloodbath_trio pts_broke_party_five
pts_broke_party_trio pts_button_mashers_five pts_button_mashers_trio pts_carried_by_random_trio pts_cc_chain_five
pts_cc_chain_trio pts_clean_sheet_duo pts_clones_five pts_clones_trio pts_comeback_15_duo pts_comeback_duo
pts_dead_time_five pts_dead_time_trio pts_deathless_party_duo pts_demolition_five pts_demolition_trio
pts_dmg_each_30k_five pts_dmg_each_30k_trio pts_dmg_sweep_duo pts_double_penta_party_duo pts_early_ff_five
pts_early_ff_trio pts_enemy_ff_five pts_enemy_ff_trio pts_everyone_scores_five pts_everyone_scores_trio
pts_farmers_five pts_farmers_trio pts_fb_gift_party_five pts_fb_gift_party_trio pts_fb_party_five pts_fb_party_trio
pts_feed_squad_five pts_feed_squad_trio pts_grand_heist_duo pts_greedy_squad_five pts_greedy_squad_trio
pts_heartbreak_five pts_heartbreak_trio pts_level_sync_five pts_level_sync_trio pts_lucky_sevens_duo
pts_mirror_kda_five pts_mirror_kda_trio pts_mvp_party_five pts_mvp_party_trio pts_never_ahead_five
pts_never_ahead_trio pts_night_owls_five pts_night_owls_trio pts_no_ff_five pts_no_ff_trio pts_nurses_five
pts_nurses_trio pts_objective_party_five pts_objective_party_trio pts_party_kills_80_duo pts_party_marathon_five
pts_party_marathon_trio pts_passengers_trio pts_penta_escort_duo pts_photo_finish_five pts_photo_finish_trio
pts_rich_party_five pts_rich_party_trio pts_rift_squad_five pts_rift_squad_trio pts_same_deaths_five
pts_same_deaths_trio pts_same_kills_five pts_same_kills_trio pts_sandbags_five pts_sandbags_trio
pts_siege_party_five pts_siege_party_trio pts_sightseers_five pts_sightseers_trio pts_snowball_fight_five
pts_snowball_fight_trio pts_stomped_five pts_stomped_trio pts_support_squad_five pts_support_squad_trio
pts_throw_15_duo pts_top_dmg_party_five pts_top_dmg_party_trio pts_top_heal_party_five pts_top_heal_party_trio
pts_top_taken_party_five pts_top_taken_party_trio pts_tower_divers_five pts_tower_divers_trio pts_ult_barrage_five
pts_ult_barrage_trio pts_ultra_marathon_duo pts_urf_party_five pts_urf_party_trio pts_ward_party_five
pts_ward_party_trio pts_weekend_warriors_five pts_weekend_warriors_trio pts_wire_to_wire_five pts_wire_to_wire_trio
ptx_ace_squad_5 ptx_all_in_lost_10 ptx_arena_duo_10 ptx_assist_kings_10 ptx_baron_party_10 ptx_blind_party_10
ptx_bloodbath_10 ptx_broke_party_10 ptx_bubble_wrap_5 ptx_button_mashers_10 ptx_carried_by_random_10
ptx_carry_randoms_5 ptx_cc_chain_10 ptx_clones_10 ptx_cold_war_5 ptx_crit_party_5 ptx_dead_time_10 ptx_demolition_10
ptx_dmg_200k_5 ptx_dmg_each_30k_10 ptx_duo_win_10 ptx_early_ff_10 ptx_elder_party_5 ptx_enemy_ff_10 ptx_even_split_5
ptx_everyone_scores_10 ptx_farmers_10 ptx_fb_gift_party_10 ptx_fb_party_10 ptx_feed_squad_10 ptx_five_stack_loss_10
ptx_fortress_5 ptx_godlike_escort_5 ptx_greedy_squad_10 ptx_grey_party_5 ptx_heartbreak_10 ptx_heist_5
ptx_immortal_duo_5 ptx_inhib_party_5 ptx_inseparable_5 ptx_invaders_5 ptx_iron_squad_5 ptx_jungle_lords_5
ptx_kda_party_5 ptx_kill_monopoly_5 ptx_kills_dont_matter_5 ptx_kills_lost_5 ptx_level_sync_10 ptx_long_lived_5
ptx_magic_and_steel_5 ptx_marathon_win_5 ptx_max_level_5 ptx_minion_snack_5 ptx_mirror_kda_10
ptx_monster_snack_party_5 ptx_mvp_party_10 ptx_never_ahead_10 ptx_night_owls_10 ptx_no_ff_10 ptx_no_tower_win_5
ptx_no_ults_5 ptx_nurses_10 ptx_objective_party_10 ptx_one_carry_5 ptx_one_sided_5 ptx_party_kills_50_5
ptx_party_marathon_10 ptx_party_speedrun_5 ptx_passengers_10 ptx_peace_win_5 ptx_photo_finish_10 ptx_quad_win_5
ptx_quadra_party_5 ptx_rich_party_10 ptx_rift_squad_10 ptx_rollercoaster_5 ptx_same_deaths_10 ptx_same_kills_10
ptx_sandbags_10 ptx_shared_nemesis_5 ptx_shared_victim_5 ptx_siege_party_10 ptx_sightseers_10 ptx_snowball_fight_10
ptx_spree_relay_5 ptx_stomp_5 ptx_stomped_10 ptx_support_squad_10 ptx_sweepers_5 ptx_sword_shield_5 ptx_thrown_5
ptx_top_dmg_party_10 ptx_top_heal_party_10 ptx_top_taken_party_10 ptx_tower_divers_10 ptx_trio_win_10
ptx_triple_crown_5 ptx_triple_party_5 ptx_true_squad_5 ptx_twin_stars_5 ptx_ult_barrage_10 ptx_urf_party_10
ptx_vision_party_5 ptx_ward_party_10 ptx_weekend_warriors_10 ptx_wire_to_wire_10 ptx_zero_hero_5 pwins_25 pwins_50
quadras_1 quadras_5 rich_10 rift_100 rift_50 role_bottom_20 role_jungle_20 role_middle_20 role_top_20
role_utility_20 rp_bottom_utility_g10 rp_bottom_utility_w10 rp_jungle_bottom_g10 rp_jungle_bottom_w10
rp_jungle_middle_g10 rp_jungle_middle_w10 rp_jungle_utility_g10 rp_jungle_utility_w10 rp_middle_bottom_g10
rp_middle_bottom_w10 rp_middle_utility_g10 rp_middle_utility_w10 rp_top_bottom_g10 rp_top_bottom_w10
rp_top_jungle_g10 rp_top_jungle_w10 rp_top_middle_g10 rp_top_middle_w10 rp_top_utility_g10 rp_top_utility_w10
share_10 shield_100k sp_all_roles_win sp_carried sp_flawless35 sp_opener sp_palindrome sp_snowman sp_stop_loss
sp_triple_ace spells_10k spree_1 stomp_10 summs_1000 surrl_20 surrw_20 taken_1m tcarry_10 tcc_10 tcourier_10
tcrit_10 tdeath_20 teyes_10 tfarmer_10 theal_10 thelper_10 tjungle_10 towers3_10 trich_10 triples_10 truedmg_100k
tshield_10 tslayer_10 tspammer_10 tspec_20 tspec_5 tsurvivor_10 ttank_10 turrets_50 tvibes_10 twrecker_10
tx_ten_day_pact ults_1000 visgame_10 vision_1000 wards_500 wins_50 wkill_200 wkill_50
""".split())

# 改标成棱彩（521 条）
_TO_PRISM = frozenset("""
aces_50 ach_found_1000 ach_found_300 alive_25 aram_500 assists_5000 barons_50 bulwark_50 cc_36k ccgame_50 champs_100
cm_open_20 cm_open_50 cm_sig_1 cm_tag_assassin_15 cm_tag_fighter_15 cm_tag_mage_15 cm_tag_marksman_15
cm_tag_support_15 cm_tag_tank_15 coin_gain_5k coin_peak_10k csmin_50 deaths_2000 dmg_10m double_500 dsteal_10
elders_10 flash_1000 fr_aff_90 fr_gift fr_squad_20 fr_streak_10 fr_wins_100 fr_witness games_500 gold_5m heal_2m
heralds_50 hidden_50 hteam_1m hx_123 hx_assists_50 hx_auto_only hx_barefoot hx_blink_blink hx_christmas hx_crit_3000
hx_cs_500 hx_deaths20_win hx_dragonslayer hx_early_brick hx_elder_heist hx_fated hx_five_roles_day hx_halloween
hx_heal_80k hx_long_shot hx_lstreak_10 hx_mirror_self hx_music_5h hx_new_year hx_pi hx_shield_50k hx_spring_eve
hx_stole_lost hx_summ_none hx_taken_150k hx_tide_turns hx_zero_dmg_win invade_1000 kills_5000 kp_100 loan_capped
loan_clean_10 long_50 losses_200 lvl18_100 magic_5m medic_50 modes_5 night_50 objdmg_10m party_200 pentas_3 pentas_5
pg_aces_600 pg_assists_20k pg_barons_100 pg_barons_300 pg_comebacks_15 pg_comebacks_50 pg_days_150 pg_dmg_50m
pg_drakes_1200 pg_drakes_400 pg_duo_200 pg_duo_500 pg_duo_w_100 pg_duo_w_300 pg_fb_100 pg_fb_300 pg_five_100
pg_five_300 pg_five_w_150 pg_five_w_50 pg_heal_20m pg_heal_5m pg_kills_10k pg_kills_50k pg_mvp_200 pg_mvp_600
pg_night_100 pg_night_25 pg_pentas_10 pg_pentas_25 pg_quad_150 pg_quad_50 pg_quadras_100 pg_quadras_30 pg_stomps_150
pg_stomps_50 pg_towers_2000 pg_trio_200 pg_trio_500 pg_trio_w_100 pg_trio_w_300 pg_weekend_200 pg_weekend_500
phys_5m pm_aram_five_10 pm_aram_trio_10 pm_arena_duo_10 pm_kiwi_duo_10 pm_kiwi_five_10 pm_kiwi_trio_10
pm_nexus_duo_1 pm_nexus_five_1 pm_nexus_trio_1 pm_ofa_duo_1 pm_ofa_five_1 pm_ofa_trio_1 pm_swarm_duo_1
pm_swarm_trio_1 pm_swift_duo_10 pm_swift_five_10 pm_swift_trio_10 pm_urf_duo_10 pm_urf_five_1 pm_urf_trio_1
ptc_pdmg_50 ptc_pdmg_75 ptc_pfarm_50 ptc_pfarm_75 ptc_pflow_25 ptc_pflow_50 ptc_pflow_75 ptc_pfun_50 ptc_pfun_75
ptc_pkill_25 ptc_pkill_50 ptc_pkill_75 ptc_plife_50 ptc_plife_75 ptc_pmode_50 ptc_pmode_75 ptc_pobj_75 ptitles_30
ptx_ace_6_10 ptx_ace_6_3 ptx_ace_squad_20 ptx_ace_squad_60 ptx_all_in_lost_200 ptx_all_in_lost_50
ptx_always_together_10 ptx_always_together_3 ptx_arena_duo_200 ptx_arena_duo_50 ptx_assist_kings_200
ptx_assist_kings_50 ptx_baron_party_200 ptx_baron_party_50 ptx_blind_party_200 ptx_blind_party_50 ptx_bloodbath_200
ptx_bloodbath_50 ptx_broke_party_200 ptx_broke_party_50 ptx_bubble_wrap_20 ptx_bubble_wrap_60 ptx_button_mashers_200
ptx_button_mashers_50 ptx_carried_by_random_200 ptx_carried_by_random_50 ptx_carry_randoms_20 ptx_carry_randoms_60
ptx_cc_chain_200 ptx_cc_chain_50 ptx_clean_sheet_10 ptx_clean_sheet_3 ptx_clones_200 ptx_clones_50 ptx_cold_war_20
ptx_cold_war_60 ptx_comeback_10 ptx_comeback_15_10 ptx_comeback_15_3 ptx_comeback_3 ptx_crit_party_20
ptx_crit_party_60 ptx_dead_time_200 ptx_dead_time_50 ptx_deathless_party_10 ptx_deathless_party_3 ptx_demolition_200
ptx_demolition_50 ptx_dmg_200k_20 ptx_dmg_200k_60 ptx_dmg_each_30k_200 ptx_dmg_each_30k_50 ptx_dmg_sweep_10
ptx_dmg_sweep_3 ptx_double_penta_party_10 ptx_double_penta_party_3 ptx_duo_win_200 ptx_duo_win_50 ptx_early_ff_200
ptx_early_ff_50 ptx_elder_party_20 ptx_elder_party_60 ptx_enemy_ff_200 ptx_enemy_ff_50 ptx_even_split_20
ptx_even_split_60 ptx_everyone_scores_200 ptx_everyone_scores_50 ptx_farmers_200 ptx_farmers_50
ptx_fb_gift_party_200 ptx_fb_gift_party_50 ptx_fb_party_200 ptx_fb_party_50 ptx_feed_squad_200 ptx_feed_squad_50
ptx_five_stack_10 ptx_five_stack_3 ptx_five_stack_loss_200 ptx_five_stack_loss_50 ptx_fortress_20 ptx_fortress_60
ptx_godlike_escort_20 ptx_godlike_escort_60 ptx_grand_heist_10 ptx_grand_heist_3 ptx_greedy_squad_200
ptx_greedy_squad_50 ptx_grey_party_20 ptx_grey_party_60 ptx_heartbreak_200 ptx_heartbreak_50 ptx_heist_20
ptx_heist_60 ptx_immortal_duo_20 ptx_immortal_duo_60 ptx_inhib_party_20 ptx_inhib_party_60 ptx_inseparable_20
ptx_inseparable_60 ptx_invaders_20 ptx_invaders_60 ptx_iron_squad_20 ptx_iron_squad_60 ptx_jungle_lords_20
ptx_jungle_lords_60 ptx_kda_party_20 ptx_kda_party_60 ptx_kill_monopoly_20 ptx_kill_monopoly_60
ptx_kills_dont_matter_20 ptx_kills_dont_matter_60 ptx_kills_lost_20 ptx_kills_lost_60 ptx_level_sync_200
ptx_level_sync_50 ptx_long_lived_20 ptx_long_lived_60 ptx_lucky_sevens_10 ptx_lucky_sevens_3 ptx_magic_and_steel_20
ptx_magic_and_steel_60 ptx_marathon_win_20 ptx_marathon_win_60 ptx_max_level_20 ptx_max_level_60 ptx_minion_snack_20
ptx_minion_snack_60 ptx_mirror_kda_200 ptx_mirror_kda_50 ptx_monster_snack_party_20 ptx_monster_snack_party_60
ptx_mvp_party_200 ptx_mvp_party_50 ptx_never_ahead_200 ptx_never_ahead_50 ptx_night_owls_200 ptx_night_owls_50
ptx_no_ff_200 ptx_no_ff_50 ptx_no_tower_win_20 ptx_no_tower_win_60 ptx_no_ults_20 ptx_no_ults_60 ptx_nurses_200
ptx_nurses_50 ptx_objective_party_200 ptx_objective_party_50 ptx_one_carry_20 ptx_one_carry_60 ptx_one_sided_20
ptx_one_sided_60 ptx_party_kills_50_20 ptx_party_kills_50_60 ptx_party_kills_80_10 ptx_party_kills_80_3
ptx_party_marathon_200 ptx_party_marathon_50 ptx_party_speedrun_20 ptx_party_speedrun_60 ptx_passengers_200
ptx_passengers_50 ptx_peace_win_20 ptx_peace_win_60 ptx_penta_escort_10 ptx_penta_escort_3 ptx_photo_finish_200
ptx_photo_finish_50 ptx_quad_win_20 ptx_quad_win_60 ptx_quadra_party_20 ptx_quadra_party_60 ptx_rich_party_200
ptx_rich_party_50 ptx_rift_squad_200 ptx_rift_squad_50 ptx_rollercoaster_20 ptx_rollercoaster_60 ptx_same_deaths_200
ptx_same_deaths_50 ptx_same_kills_200 ptx_same_kills_50 ptx_sandbags_200 ptx_sandbags_50 ptx_shared_nemesis_20
ptx_shared_nemesis_60 ptx_shared_victim_20 ptx_shared_victim_60 ptx_siege_party_200 ptx_siege_party_50
ptx_sightseers_200 ptx_sightseers_50 ptx_snowball_fight_200 ptx_snowball_fight_50 ptx_spree_relay_20
ptx_spree_relay_60 ptx_stomp_20 ptx_stomp_60 ptx_stomped_200 ptx_stomped_50 ptx_support_squad_200
ptx_support_squad_50 ptx_sweepers_20 ptx_sweepers_60 ptx_sword_shield_20 ptx_sword_shield_60 ptx_throw_15_10
ptx_throw_15_3 ptx_thrown_20 ptx_thrown_60 ptx_top_dmg_party_200 ptx_top_dmg_party_50 ptx_top_heal_party_200
ptx_top_heal_party_50 ptx_top_taken_party_200 ptx_top_taken_party_50 ptx_tower_divers_200 ptx_tower_divers_50
ptx_trio_win_200 ptx_trio_win_50 ptx_triple_crown_20 ptx_triple_crown_60 ptx_triple_party_20 ptx_triple_party_60
ptx_triple_threat_10 ptx_triple_threat_3 ptx_true_squad_20 ptx_true_squad_60 ptx_twin_stars_20 ptx_twin_stars_60
ptx_ult_barrage_200 ptx_ult_barrage_50 ptx_ultra_marathon_10 ptx_ultra_marathon_3 ptx_urf_party_200 ptx_urf_party_50
ptx_vision_party_20 ptx_vision_party_60 ptx_ward_party_200 ptx_ward_party_50 ptx_weekend_warriors_200
ptx_weekend_warriors_50 ptx_wire_to_wire_200 ptx_wire_to_wire_50 ptx_zero_hero_20 ptx_zero_hero_60 pwins_100
quadras_20 rich_50 rift_500 role_all_20 role_bottom_100 role_jungle_100 role_middle_100 role_top_100
role_utility_100 rp_bottom_utility_g200 rp_bottom_utility_g50 rp_bottom_utility_w50 rp_jungle_bottom_g200
rp_jungle_bottom_g50 rp_jungle_bottom_w50 rp_jungle_middle_g200 rp_jungle_middle_g50 rp_jungle_middle_w50
rp_jungle_utility_g200 rp_jungle_utility_g50 rp_jungle_utility_w50 rp_middle_bottom_g200 rp_middle_bottom_g50
rp_middle_bottom_w50 rp_middle_utility_g200 rp_middle_utility_g50 rp_middle_utility_w50 rp_top_bottom_g200
rp_top_bottom_g50 rp_top_bottom_w50 rp_top_jungle_g200 rp_top_jungle_g50 rp_top_jungle_w50 rp_top_middle_g200
rp_top_middle_g50 rp_top_middle_w50 rp_top_utility_g200 rp_top_utility_g50 rp_top_utility_w50 share_50 shield_1m
sp_champs_won50 sp_dmg_no_kill sp_double_dragon sp_fall sp_hof_legend sp_meta_answer sp_no_kill_mvp sp_penta_loss
spells_100k spree_10 stomp_50 summs_10k tcarry_200 tcarry_50 tcc_200 tcc_50 tcourier_200 tcourier_50 tcrit_200
tcrit_50 teyes_30 tfarmer_200 tfarmer_50 theal_200 theal_50 thelper_200 thelper_50 tjungle_200 tjungle_50 towers3_50
trich_200 trich_50 triples_50 truedmg_1m tshield_200 tshield_50 tslayer_200 tslayer_50 tspammer_200 tspammer_50
tspec_200 tsurvivor_200 tsurvivor_50 ttank_200 ttank_50 tvibes_200 tvibes_50 twrecker_200 twrecker_50 tx_all_nighter
tx_avengers tx_convoy8 tx_five_marksmen tx_five_supports tx_marathon_session tx_rotating_captain tx_valentine
ults_10k visgame_50 vision_5000 wards_2000 wcast_20k wins_300 wkill_1000 zero_3
""".split())

# 长期目标（256 条 + ④a 的 1 条）：范围内预计 > 3,000 局。保留原 id / 门槛 / 档位，名人堂条件不得单独引用
BEYOND = frozenset("""
ach_found_3000 cc_100k cm_open_100 cm_secret_20 cm_sig_10 cm_sig_50 coin_gain_50k coin_peak_100k fame_buy_all
fr_five_1 hidden_82 hx_debut_penta hx_friday13 hx_gold_40k hx_kills_40 hx_leap_day hx_ninety hx_penta_no_ult
hx_six_same hx_solo_baron hx_streak_20 hx_support_penta hx_vision_200 modes_8 pentas_25 pentas_50 pg_assists_100k
pg_assists_400k pg_barons_800 pg_comebacks_150 pg_comebacks_400 pg_dmg_1000m pg_dmg_200m pg_drakes_3000 pg_fb_800
pg_five_1000 pg_five_w_500 pg_heal_100m pg_kills_200k pg_mvp_1500 pg_night_250 pg_night_600 pg_pentas_60
pg_quad_1000 pg_quad_400 pg_quadras_250 pg_stomps_400 pg_trio_1500 pg_trio_w_800 pg_weekend_1200 pm_arena_duo_50
pm_kiwi_five_50 pm_kiwi_trio_50 pm_nexus_duo_10 pm_nexus_duo_50 pm_nexus_five_10 pm_nexus_five_50 pm_nexus_trio_10
pm_nexus_trio_50 pm_ofa_duo_10 pm_ofa_duo_50 pm_ofa_five_10 pm_ofa_five_50 pm_ofa_trio_10 pm_ofa_trio_50
pm_swarm_duo_10 pm_swarm_duo_50 pm_swarm_trio_10 pm_swarm_trio_50 pm_swift_five_50 pm_swift_trio_50 pm_urf_duo_50
pm_urf_five_10 pm_urf_five_50 pm_urf_trio_10 pm_urf_trio_50 ptitles_100 ptx_ace_6_25 ptx_ace_6_60 ptx_ace_squad_150
ptx_all_in_lost_500 ptx_always_together_25 ptx_always_together_60 ptx_arena_duo_500 ptx_assist_kings_500
ptx_baron_party_500 ptx_blind_party_500 ptx_bloodbath_500 ptx_broke_party_500 ptx_bubble_wrap_150
ptx_button_mashers_500 ptx_carried_by_random_500 ptx_carry_randoms_150 ptx_cc_chain_500 ptx_clean_sheet_25
ptx_clean_sheet_60 ptx_clones_500 ptx_cold_war_150 ptx_comeback_15_25 ptx_comeback_15_60 ptx_comeback_25
ptx_comeback_60 ptx_crit_party_150 ptx_dead_time_500 ptx_deathless_party_25 ptx_deathless_party_60
ptx_demolition_500 ptx_dmg_200k_150 ptx_dmg_each_30k_500 ptx_dmg_sweep_25 ptx_dmg_sweep_60 ptx_double_penta_party_25
ptx_double_penta_party_60 ptx_duo_win_500 ptx_early_ff_500 ptx_elder_party_150 ptx_enemy_ff_500 ptx_even_split_150
ptx_everyone_scores_500 ptx_farmers_500 ptx_fb_gift_party_500 ptx_fb_party_500 ptx_feed_squad_500 ptx_five_stack_25
ptx_five_stack_60 ptx_five_stack_loss_500 ptx_fortress_150 ptx_godlike_escort_150 ptx_grand_heist_25
ptx_grand_heist_60 ptx_greedy_squad_500 ptx_grey_party_150 ptx_heartbreak_500 ptx_heist_150 ptx_immortal_duo_150
ptx_inhib_party_150 ptx_inseparable_150 ptx_invaders_150 ptx_iron_squad_150 ptx_jungle_lords_150 ptx_kda_party_150
ptx_kill_monopoly_150 ptx_kills_dont_matter_150 ptx_kills_lost_150 ptx_level_sync_500 ptx_long_lived_150
ptx_lucky_sevens_25 ptx_lucky_sevens_60 ptx_magic_and_steel_150 ptx_marathon_win_150 ptx_max_level_150
ptx_minion_snack_150 ptx_mirror_kda_500 ptx_monster_snack_party_150 ptx_mvp_party_500 ptx_never_ahead_500
ptx_night_owls_500 ptx_no_ff_500 ptx_no_tower_win_150 ptx_no_ults_150 ptx_nurses_500 ptx_objective_party_500
ptx_one_carry_150 ptx_one_sided_150 ptx_party_kills_50_150 ptx_party_kills_80_25 ptx_party_kills_80_60
ptx_party_marathon_500 ptx_party_speedrun_150 ptx_passengers_500 ptx_peace_win_150 ptx_penta_escort_25
ptx_penta_escort_60 ptx_photo_finish_500 ptx_quad_win_150 ptx_quadra_party_150 ptx_rich_party_500 ptx_rift_squad_500
ptx_rollercoaster_150 ptx_same_deaths_500 ptx_same_kills_500 ptx_sandbags_500 ptx_shared_nemesis_150
ptx_shared_victim_150 ptx_siege_party_500 ptx_sightseers_500 ptx_snowball_fight_500 ptx_spree_relay_150
ptx_stomp_150 ptx_stomped_500 ptx_support_squad_500 ptx_sweepers_150 ptx_sword_shield_150 ptx_throw_15_25
ptx_throw_15_60 ptx_thrown_150 ptx_top_dmg_party_500 ptx_top_heal_party_500 ptx_top_taken_party_500
ptx_tower_divers_500 ptx_trio_win_500 ptx_triple_crown_150 ptx_triple_party_150 ptx_triple_threat_25
ptx_triple_threat_60 ptx_true_squad_150 ptx_twin_stars_150 ptx_ult_barrage_500 ptx_ultra_marathon_25
ptx_ultra_marathon_60 ptx_urf_party_500 ptx_vision_party_150 ptx_ward_party_500 ptx_weekend_warriors_500
ptx_wire_to_wire_500 ptx_zero_hero_150 quadras_100 role_all_100 rp_bottom_utility_w200 rp_jungle_bottom_w200
rp_jungle_middle_w200 rp_jungle_utility_w200 rp_middle_bottom_w200 rp_middle_utility_w200 rp_top_bottom_w200
rp_top_jungle_w200 rp_top_middle_w200 rp_top_utility_w200 sp_double_steal sp_midnight_penta sp_penta_b2b
sp_penta_steal streak_15 tcarry_500 tcc_500 tcourier_500 tcrit_500 teyes_200 teyes_500 tfarmer_500 theal_500
thelper_500 tjungle_500 trich_500 tshield_500 tslayer_500 tspammer_500 tspec_500 tsurvivor_500 ttank_500 tvibes_500
twrecker_500 tx_copy_paste tx_misery_convoy tx_penta_interrupted tx_two_pentas_night
""".split()) | _X.BEYOND | _X2.BEYOND   # ④a：loan_comeback_3（以借翻盘 ×3，约 6,000 局）；④b：rs_again_5（连续 5 局被对线单杀）。名人堂只能放进任一组

# 英雄成就（每个英雄一份，按基础 id）：标棱彩实际约 200–250 个该英雄的局 → 黄金；首次四杀约 50 局 → 黄金；
# 招牌技能 cs_sig 的门槛每个英雄不同（300 次大招 … 5,000 次 Q），英雄彩蛋 cs_secret 各英雄差别大：都暂不动，逐个核。
CHAMP_RELABEL = {"champ_games_200": GLD, "champ_wins_100": GLD, "champ_dmg_5m": GLD, "champ_mvps_50": GLD,
                 "champ_quadras_1": GLD}

# 旗舰成就（coins.FLAGSHIP_IDS，解锁固定发 100 币）保持棱彩，不改标签。
FLAGSHIP_KEEP = frozenset({"coin_perfect"})
RELABEL = {i: r for i, r in {**{i: SIL for i in _TO_SILVER}, **{i: GLD for i in _TO_GOLD}, **{i: PRM for i in _TO_PRISM}}.items()
           if i not in FLAGSHIP_KEEP}
assert not (set(RELABEL) & BEYOND), "beyond 成就不改标签"

# 新手首档：(族, 门槛, 中文名, English)。全部白银、个人。flash 族的说明不在 titles.FAMILY_META 里，单独给。
FIRST_TIERS = (
    ("games", 3, "热身", "Warm-Up"),
    ("wins", 1, "首胜", "Off the Mark"),
    ("kills", 10, "十斩", "First Ten"),
    ("assists", 20, "递刀", "Handoff"),
    ("dmg", 30_000, "小试牛刀", "First Cut"),
    ("taken", 50_000, "挨得住", "Took a Hit"),
    ("gold", 20_000, "零花钱", "Pocket Money"),
    ("cs", 200, "两百刀", "Two Hundred CS"),
    ("vision", 50, "初见光", "First Light"),
    ("wards", 20, "插眼新手", "Ward Rookie"),
    ("deaths", 10, "复活体验", "Respawn Tour"),
    ("hteam", 10_000, "小药箱", "First Aid Kit"),
    ("cc", 120, "小控场", "Light Control"),
    ("spells", 1000, "技能热身", "Spell Warm-Up"),
    ("ults", 30, "大招初响", "First Ultimates"),
    ("summs", 20, "召唤师入门", "Summoner Basics"),
    ("flash", 10, "闪一下", "Blink"),
    ("turrets", 3, "拔塔", "First Towers"),
    ("double", 3, "双杀初体验", "Double Debut"),
    ("party", 3, "一起来", "Together"),
)
FLASH_META = ("a_fight", "flash_casts", "累计用闪现 {n} 次", "Flash {n} times in total")

# ---------------------------------------------------------------- mode / sub
ARAM_COUNTERS = frozenset({"aram", "kiwi", "sp_snowman"}) | _X.ARAM_COUNTERS | _X3.ARAM_COUNTERS          # ④a 大乱斗系列（ach_expand）
MAYHEM_COUNTERS = frozenset({"kiwi"}) | _X.MAYHEM_COUNTERS | _X3.MAYHEM_COUNTERS     # ④c-1 海克斯成就（ach_expand3）
RIFT_COUNTERS = frozenset({
    "rift", "vision", "wards", "ward_kills", "visgame", "drakes", "heralds", "barons", "elders", "baron_steals",
    "dragon_steals", "csmin8", "invade", "objdmg", "towers3", "ftower", "sp_lighthouse", "sp_cs_machine",
    "sp_double_dragon", "sp_double_steal", "hx_barefoot", "hx_solo_baron", "hx_dragonslayer", "hx_elder_heist",
    "hx_stole_lost", "hx_early_brick", "hx_vision_200", "role_TOP", "role_JUNGLE", "role_MIDDLE", "role_BOTTOM",
    "role_UTILITY", "role_all"}) | _X.RIFT_COUNTERS | _X2.RIFT_COUNTERS
ARENA_COUNTERS = frozenset({"arena"})
RANKED_COUNTERS = _X2.RANKED_COUNTERS                 # ④b 排位系列（ach_expand2）：queue 420 / 440
RANKED_SUB = _X2.RANKED_SUB                           # 灵活组排五排 → flex；其余两种排位都算 → ""
ROAST = _X2.ROAST                                     # ④b 惨剧 / 行为：公开战报受 discord_comments 控制


def mode_of(e: dict) -> tuple[str, str]:
    """→ (mode, sub)。组队成就一律 party（组排是更强的条件）；子标签按计数项。排位成就（④b）按计数项归 ranked。"""
    c = str(e.get("counter") or "")
    if e.get("kind") == "team":
        sub = ""
        if c.startswith("pm:"):
            mk = c.split(":")[1]
            sub = "mayhem" if mk == "kiwi" else "aram" if mk == "aram" else "arena" if mk == "arena" else ""
        return "party", sub
    if c in RANKED_COUNTERS:
        return "ranked", RANKED_SUB.get(c, "")
    if c in ARAM_COUNTERS:
        return "aram", "mayhem" if c in MAYHEM_COUNTERS else ""
    if c in RIFT_COUNTERS:
        return "general", "rift"
    if c in ARENA_COUNTERS:
        return "general", "arena"
    return "general", ""


# ---------------------------------------------------------------- stateless（只靠这一局就能判定；云端「本局达成」用）
STATELESS = frozenset("""
sp_both_crowns sp_hexagon sp_all_top3 sp_all_last sp_penta_loss sp_penta_steal sp_no_kill_mvp sp_palindrome
sp_round_dmg sp_carried sp_dmg_no_kill sp_one_army sp_lighthouse sp_cs_machine sp_hour_win sp_flawless35
sp_double_dragon sp_double_steal sp_triple_ace sp_alpha_omega sp_shutout sp_snowman sp_midnight_penta
sp_three_titles sp_five_titles
hx_date_kd hx_pi hx_123 hx_stairs hx_zero_dmg_win hx_exact_gold hx_cs_66 hx_straight hx_do_no_harm hx_punching_bag
hx_kills_40 hx_assists_50 hx_deaths20_win hx_dmg_150k hx_cs_500 hx_vision_200 hx_taken_150k hx_gold_40k
hx_crit_3000 hx_shield_50k hx_heal_80k hx_flawless_penta hx_support_penta hx_stole_lost hx_elder_heist
hx_dragonslayer hx_solo_baron hx_early_brick hx_auto_only hx_summ_none hx_penta_no_ult hx_blink_blink
hx_give_take hx_back_from_dead hx_blitzed hx_ninety hx_new_year hx_halloween hx_spring_eve hx_friday13
hx_sunrise hx_lunch hx_leap_day hx_six_same hx_barefoot
""".split()) | _X.STATELESS | _X2.STATELESS


_ORDER = {SIL: 0, GLD: 1, PRM: 2}


def monotone(entries: list) -> None:
    """同一条链（同族、同英雄、同计数项）按门槛从低到高，beyond 档的标签不低于它下面最高的那一档：
    下面的档改标签升上去了，beyond 档保留原档位就会出现「更难的反而档位更低」，这里把它抬平。只抬不降。"""
    chains: dict = {}
    for e in entries:
        chains.setdefault((e["family"], e.get("cid", 0), e.get("counter")), []).append(e)
    for g in chains.values():
        g.sort(key=lambda e: (e["need"], e["id"]))
        top = -1
        for e in g:
            r = _ORDER.get(e["rarity"], 0)
            if e.get("beyond") and r < top:
                e["rarity"] = next(k for k, v in _ORDER.items() if v == top)
            top = max(top, _ORDER.get(e["rarity"], 0))


def apply(e: dict) -> None:
    """就地给一条目录条目加 rarity0 / mode / sub / stateless / beyond / roast，并按标准改档位标签。"""
    aid = e["id"]
    base = aid.partition("@")[0]
    e["rarity0"] = e["rarity"]
    new = RELABEL.get(aid) or (CHAMP_RELABEL.get(base) if e.get("scope") == "champ" else None)
    if new:
        e["rarity"] = new
    e["mode"], e["sub"] = mode_of(e)
    e["stateless"] = aid in STATELESS
    e["beyond"] = aid in BEYOND
    e["roast"] = aid in ROAST
