BEGIN;
DROP MATERIALIZED VIEW IF EXISTS public.v_country_year;

CREATE MATERIALIZED VIEW public.v_country_year AS
SELECT
    c.iso3 AS country_iso3,
    c.name AS country_name,
    o.year,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'IT.MLT.MAIN') AS it_mlt_main,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'IT.CEL.SETS') AS it_cel_sets,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'IT.NET.USER.ZS') AS it_net_user_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'BX.GSR.CCIS.ZS') AS bx_gsr_ccis_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'AG.SRF.TOTL.K2') AS ag_srf_totl_k2,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'AG.LND.AGRI.K2') AS ag_lnd_agri_k2,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'ER.FSH.AQUA.MT') AS er_fsh_aqua_mt,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'ER.FSH.CAPT.MT') AS er_fsh_capt_mt,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'ER.FSH.PROD.MT') AS er_fsh_prod_mt,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'PA.NUS.FCRF') AS pa_nus_fcrf,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'FD.AST.PRVT.GD.ZS') AS fd_ast_prvt_gd_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'FP.CPI.TOTL.ZG') AS fp_cpi_totl_zg,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'FM.LBL.BMNY.GD.ZS') AS fm_lbl_bmny_gd_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'EN.GHG.ALL.MT.CE.AR5') AS en_ghg_all_mt_ce_ar5,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'EN.GHG.CO2.MT.CE.AR5') AS en_ghg_co2_mt_ce_ar5,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'EN.GHG.CO2.PC.CE.AR5') AS en_ghg_co2_pc_ce_ar5,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'EN.GHG.CH4.MT.CE.AR5') AS en_ghg_ch4_mt_ce_ar5,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'EN.GHG.N2O.IP.MT.CE.AR5') AS en_ghg_n2o_ip_mt_ce_ar5,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'SM.POP.NETM') AS sm_pop_netm,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'SM.POP.RHCR.EA') AS sm_pop_rhcr_ea,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'SL.TLF.ACTI.1524.ZS') AS sl_tlf_acti_1524_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'SL.TLF.ACTI.FE.ZS') AS sl_tlf_acti_fe_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'SP.POP.0004.FE.5Y') AS sp_pop_0004_fe_5y,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'SP.POP.0004.MA.5Y') AS sp_pop_0004_ma_5y,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'SP.POP.0014.FE.ZS') AS sp_pop_0014_fe_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'SP.POP.0014.MA.ZS') AS sp_pop_0014_ma_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'TX.VAL.MRCH.CD.WT') AS tx_val_mrch_cd_wt,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'TM.VAL.MRCH.CD.WT') AS tm_val_mrch_cd_wt,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'TG.VAL.TOTL.GD.ZS') AS tg_val_totl_gd_zs,
    MAX(o.value) FILTER (WHERE o.indicator_code = 'TM.VAL.FOOD.ZS.UN') AS tm_val_food_zs_un
FROM public.countries c
JOIN public.observations o ON o.country_iso3 = c.iso3
GROUP BY c.iso3, c.name, o.year;

CREATE UNIQUE INDEX v_country_year_country_year_idx
    ON public.v_country_year (country_iso3, year);
CREATE INDEX v_country_year_year_idx
    ON public.v_country_year (year);

COMMIT;

COMMENT ON MATERIALIZED VIEW public.v_country_year IS
    'Wide country-year materialized view with 30 selected WDI indicators; NULL means missing, never imputed.';
GRANT SELECT ON public.v_country_year TO agent_readonly;

REFRESH MATERIALIZED VIEW CONCURRENTLY public.v_country_year;
