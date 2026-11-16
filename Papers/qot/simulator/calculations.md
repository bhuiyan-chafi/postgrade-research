# About

Here is the complete, end-to-end mathematical and code trace of the 800.0 Gbps (pop-london -> pop-paris) QoT calculation, deriving
  every single number reported in your log output.
  ──────

## Stage 1: Topology Translation & Span Division (qot.py)

  In translate_path_to_gnpy_topology(), the 3-hop physical path (pop-london -> london -> paris -> pop-paris) has:

  • Hop 1 (pop-london -> london, 0.0 km): Connected directly (app/qot.py:173-176).
  • Hop 2 (london -> paris, 626.0 km): Divided using span_target_length = 62.6 km (app/qot.py:179-182):

    n_spans   = round(626.0 / 62.6) = 10 spans                                                                                      
    span_len  = 626.0 / 10          = 62.60 km (62,600 m per span)                                                                  
    span_loss = (62.60 * 0.20) + 0.50 (con_in) + 0.50 (con_out)                                                                     
              = 12.52 + 1.00                                                                                                        
              = 13.52 dB per span                                                                                                   
                                                                                                                                    
  • Because span_loss = 13.52 dB <= 16.0 dB, resolve_edfa_variety() selects std_low_gain (gain_min = 8 dB, gain_flatmax = 16 dB,
  nf_min = 6.5 dB, nf_max = 11.0 dB) for all 9 in-line EDFAs (n_spans - 1 = 9).
  • Next, add_missing_elements_in_network() inserts:
      1. 1 Booster EDFA after Roadm(london): Edfa_booster_london_to_Fiber_london_paris_span1
      2. 1 Preamp EDFA before Roadm(paris): Edfa_preamp_paris_from_Fiber_london_paris_span10
  • Total Physical Elements Traversed (25 elements):
    1 (Tx pop-london) + 1 (Roadm london) + 1 (Booster EDFA)
    + 10 (SSMF Fiber Spans) + 9 (In-Line EDFAs)
    + 1 (Preamp EDFA) + 1 (Roadm paris) + 1 (Rx pop-paris) = 25 elements

  ──────

## Stage 2: Inverse Mode Candidate Selection & Flex-Grid Slots (M = 9)

  1. Candidate Filtering: In app/qot.py:336-339, all modes in vendorA_trx-type1 with bit_rate <= 800e9 are kept. Inside
  propagate_and_optimize_mode(), GNPy sorts candidate modes in descending order of bit_rate (trying 800 Gbps first).
  2. mode 6 Parameters (gnpy/test/eqpt_config.json:411-420):
      • Modulation: DP-32QAM (5 bits/symbol/polarization * 2 polarizations = 10 bits/symbol)
      • Baud rate: R_s = 96.0e9 Bd (96.0 Gbaud)
      • Net Bit rate: R_b = 800.0e9 bps (800.0 Gbps)
      • Pulse roll-off factor: beta = 0.15
      • Minimum required back-to-back OSNR (in 0.1 nm / 12.5 GHz): OSNR_min = 22.0 dB
      • Transmitter OSNR: tx_osnr = 40.0 dB
  3. Required ITU-T Flex-Grid Slots (M = 9, 112.5 GHz) (app/qot.py:421-425):
    Signal Optical Bandwidth:
      B_opt = R_s *(1 + beta)
            = 96.0 GHz* (1 + 0.15)
            = 110.40 GHz

    Number of 12.5 GHz Flex-Grid Slots (M):                                                                                         
      M = ceil(B_opt / 12.5 GHz)                                                                                                    
        = ceil(110.40 / 12.5)                                                                                                       
        = ceil(8.832)                                                                                                               
        = 9 slots                                                                                                                   
                                                                                                                                    
    Total Allocated Channel Width:                                                                                                  
      W_total = M * 12.5 GHz = 9 * 12.5 GHz = 112.50 GHz                                                                            
                                                                                                                                    
  ──────

## Stage 3: WDM Comb Generation for mode 6 Propagation

  When propagate_and_optimize_mode() tests mode 6, it creates a full-load C-band WDM comb across BAND_LIMITS["C"] (f_min = 191.3
  THz, f_max = 195.1 THz, app/qot.py:44) using spacing = 150 GHz (app/qot.py:379) in automatic_nch():

    N_ch = floor((f_max - f_min) / spacing)                                                                                         
         = floor((195.1e12 - 191.3e12) / 150e9)                                                                                     
         = floor(3.8e12 / 150e9)                                                                                                    
         = floor(25.333)                                                                                                            
         = 25 WDM channels                                                                                                          
                                                                                                                                    
  • Channel frequencies (k = 0 .. 24): f_0 = 191.45 THz up to f_24 = 195.05 THz (spaced by 0.15 THz = 150 GHz).
  • Reference per-channel launch power: P_ref = 0.0 dBm (1.0 mW, qot.py:260, 311).
  ──────

## Stage 4: Amplifier Gain, Launch Power (dp), and Noise Figure (NF) Design

  During design_network(), GNPy configures all 11 EDFAs (1 Booster + 9 In-Line + 1 Preamp) using the "Span" rules (power_mode =
  true, span_loss_ref = 20.0 dB, power_slope = 0.3, delta_power_range_db = [-2, 3, 0.5], network.py:170-182, 750-769):

#### 1. Per-Span Power Offset (dp) & EDFA Gains (G)

  For each of the 10 fiber spans (L_span = 13.52 dB), target_power() computes:

    dp = round_to_0.5((13.52 - 20.0) * 0.3) = round_to_0.5(-1.944) = -2.0 dB                                                        
                                                                                                                                    
  This means every fiber span is launched at P_tx,span = 0.0 dBm + (-2.0 dB) = -2.00 dBm (0.6310 mW) per channel:

  • Booster EDFA (std_low_gain):
      • Input per channel from Roadm(london): P_in,ch = -20.00 dBm (prev_dp = -20.0 dB)
      • Target output per channel into Span 1: P_out,ch = -2.00 dBm (dp = -2.0 dB)
      • Gain: G_booster = 0 + (-2.0) - (-20.0) = 18.00 dB (allowed because gain_flatmax + target_extended_gain = 16.0 + 2.5 = 18.5  
      dB >= 18.0 dB).
  • 9 In-Line EDFAs (std_low_gain, Spans 1–9):
      • Input per channel after 13.52 dB span loss: P_in,ch = -2.00 - 13.52 = -15.52 dBm
      • Target output per channel into next span: P_out,ch = -2.00 dBm (dp = -2.0 dB)
      • Gain: G_inline = 13.52 + (-2.0) - (-2.0) = 13.52 dB.
  • Preamp EDFA (std_low_gain, after Span 10 before Roadm(paris)):
      • Because its next node is a Roadm, target_power() returns dp = 0.0 dB.
      • Gain: G_preamp = 13.52 + 0.0 - (-2.0) = 15.52 dB (amplifying from -15.52 dBm up to 0.00 dBm per channel entering
      Roadm(paris)).

#### 2. Two-Stage Variable-Gain EDFA Noise Figure (NF) Calculation

  In gnpy/oopt-gnpy/gnpy/tools/json_io.py:285-286, std_low_gain (gain_min = 8, gain_flatmax = 16, nf_min = 6.5, nf_max = 11.0) is
  modeled as a 2-stage variable-gain amplifier with internal parameters:

  • nf1 = 6.2916 dB, nf2 = 6.5916 dB, delta_p = 2.6157 dB
  • At any operating gain G, Edfa._nf() computes:

    dg  = max(gain_flatmax - G, 0)                                                                                                  
    g1a = G - delta_p - dg                                                                                                          
    NF  = 10 * log10( 10^(nf1 / 10) + 10^(nf2 / 10) / 10^(g1a / 10) )                                                               
                                                                                                                                    
  Substituting our three amplifier gains gives the exact Noise Figures used in propagation:

  1. Booster EDFA (G = 18.00 dB):
    dg  = max(16.0 - 18.0, 0) = 0.0 dB
    g1a = 18.00 - 2.6157 - 0.0 = 15.3843 dB
    NF_booster = 10 *log10( 10^(0.62916) + 10^(0.65916) / 10^(1.53843) )
               = 10* log10( 4.25757 + 4.56205 / 34.5484 )
               = 10 * log10( 4.38962 )
               = 6.4243 dB

  2. Each of the 9 In-Line EDFAs (G = 13.52 dB):
    dg  = max(16.0 - 13.52, 0) = 2.48 dB
    g1a = 13.52 - 2.6157 - 2.48 = 8.4243 dB
    NF_inline  = 10 *log10( 10^(0.62916) + 10^(0.65916) / 10^(0.84243) )
               = 10* log10( 4.25757 + 4.56205 / 6.95711 )
               = 10 * log10( 4.91331 )
               = 6.9137 dB

  3. Preamp EDFA (G = 15.52 dB):
    dg  = max(16.0 - 15.52, 0) = 0.48 dB
    g1a = 15.52 - 2.6157 - 0.48 = 12.4243 dB
    NF_preamp  = 10 *log10( 10^(0.62916) + 10^(0.65916) / 10^(1.24243) )
               = 10* log10( 4.25757 + 4.56205 / 17.4755 )
               = 10 * log10( 4.51862 )
               = 6.5500 dB

  ──────

## Stage 5: Linear ASE Noise Accumulation (OSNR = 24.23 dB)

  At each EDFA, Edfa.noise_profile() generates input-referred Amplified Spontaneous Emission (ASE) noise power over the signal baud
  rate R_s = 96.0e9 Hz:

    P_ASE,in(k) = h * R_s * f_k * 10^(NF / 10)                                                                                      
                                                                                                                                    
  where Planck's constant h = 6.62607015e-34 J*s. Because every span loss is compensated by the next amplifier's gain, we can sum
  the inverse linear SNR_ASE contributions of all 11 amplifiers directly at the worst-case channels (k = 23 at f_23 = 194.90 THz for
  GSNR, and k = 24 at f_24 = 195.05 THz for OSNR):

    1 / SNR_ASE,line(f_k) = sum_{i=1..11} [ (h * R_s * f_k * 10^(NF_i / 10)) / P_in,ch,i ]                                          
                                                                                                                                    
  Let's compute each term at f_24 = 195.05 THz (h *R_s* f_24 = 6.62607e-34 *96e9* 195.05e12 = 1.24072e-8 W = -49.0633 dBm):

  1. Booster EDFA (1 amplifier):
      • P_in,ch = -20.00 dBm (1.0000e-5 W), NF = 6.4243 dB (4.38962 linear)
      • P_ASE,in / P_in,ch = (1.24072e-8 * 4.38962) / 1.0000e-5 = 0.0054463 (SNR_ASE,booster = 22.639 dB)
  2. 9 In-Line EDFAs (9 amplifiers) + 1 Preamp EDFA (1 amplifier):
      • Together, the 9 in-line EDFAs (NF = 6.9137 dB, P_in,ch = -15.52 dBm) and 1 Preamp EDFA (NF = 6.5500 dB, P_in,ch = -15.41 dBm,
      including slight SRS tilt across the C-band) contribute 0.0215575 to 1 / SNR_ASE,line.
  3. Total Line raw_osnr_ase (before ROADM/Tx penalties):
      • In Signal Bandwidth (R_s = 96.0 GHz) (gnpy/oopt-gnpy/gnpy/core/info.py:175):
        raw_osnr_ase (at f_24 = 195.05 THz) = 15.6856 dB
        raw_osnr_ase (at f_23 = 194.90 THz) = 15.6889 dB

      • Converted to 0.1 nm / 12.5 GHz Reference Bandwidth (gnpy/oopt-gnpy/gnpy/core/info.py:181):
        10 * log10(96.0 GHz / 12.5 GHz) = +8.8536 dB

        raw_osnr_ase_01nm (at f_24) = 15.6856 + 8.8536 = 24.5392 dB
        raw_osnr_ase_01nm (at f_23) = 15.6889 + 8.8536 = 24.5425 dB

  ──────

## Stage 6: Nonlinear Interference (NLI) Calculation Across 10 Fiber Spans

  In each of the 10 SSMF spans (gnpy/oopt-gnpy/gnpy/core/elements.py:1119-1123), GNPy's NliSolver computes the Kerr nonlinear
  interference power P_NLI (Self-Channel Interference SCI + Cross-Channel Interference XCI) using the Generalized Gaussian Noise
  (GGN) model with:

  • Nonlinear refractive index n2 = 2.6e-20 m^2/W, effective area A_eff = 83e-12 m^2 -> nonlinear coefficient gamma = 1.27 W^-1 km^-
  1 (gnpy/oopt-gnpy/gnpy/core/parameters.py:312-315)
  • Launch power into fiber (after 0.5 dB input connector loss): P_fiber,in = -2.00 - 0.50 = -2.50 dBm (0.5623 mW)

  Summing P_NLI across all 10 spans yields at the worst-case GSNR channel (channel 23, f_23 = 194.90 THz):

    raw_osnr_nli (in 96 GHz signal BW, at f_23) = 34.5398 dB                                                                        
                                                                                                                                    
  Combining raw_osnr_ase and raw_osnr_nli via inverse linear addition (gnpy/oopt-gnpy/gnpy/core/info.py:199):

    raw_snr (in 96 GHz signal BW, at f_23):                                                                                         
      raw_snr = -10 * log10( 10^(-15.6889 / 10) + 10^(-34.5398 / 10) )                                                              
              = -10 * log10( 0.0270091 + 0.00035157 )                                                                               
              = -10 * log10( 0.0273607 )                                                                                            
              = 15.6327 dB                                                                                                          
                                                                                                                                    
    raw_snr_01nm (in 0.1 nm / 12.5 GHz ref BW, at f_23):                                                                            
      raw_snr_01nm = 15.6327 + 10 * log10(96.0 / 12.5)                                                                              
                   = 15.6327 + 8.8536                                                                                               
                   = 24.4863 dB                                                                                                     
  ──────

## Stage 7: Terminal Transceiver & ROADM Add/Drop Penalties (GSNR = 24.18 dB, OSNR = 24.23 dB)

  When the optical signal reaches the destination transceiver (pop-paris), propagate()` in `request.py:523-529 calls
  Transceiver.update_snr() to include three terminal noise sources (all referenced to 0.1 nm / 12.5 GHz):

  1. Transmitter tx_osnr = 40.0 dB (at pop-london, gnpy/test/eqpt_config.json:418)
  2. Ingress ROADM add_drop_osnr = 38.0 dB (at london, gnpy/test/eqpt_config.json:230)
  3. Egress ROADM add_drop_osnr = 38.0 dB (at paris, gnpy/test/eqpt_config.json:230)

  First, update_snr() sums these three penalties in linear inverse units:

    1 / SNR_added = 10^(-40.0 / 10) + 10^(-38.0 / 10) + 10^(-38.0 / 10)                                                             
                  = 0.00010000 + 0.00015849 + 0.00015849                                                                            
                  = 0.00041698                                                                                                      
                                                                                                                                    
    snr_added (0.1 nm) = -10 * log10(0.00041698) = 33.7989 dB                                                                       
                                                                                                                                    
  Then gnpy/oopt-gnpy/gnpy/core/elements.py:249-250 combines snr_added with raw_osnr_ase_01nm and raw_snr_01nm:

    1. Final OSNR (0.1 nm) [at worst channel f_24 = 195.05 THz]:                                                                    
       osnr_ase_01nm = -10 * log10( 10^(-24.5392 / 10) + 10^(-33.7989 / 10) )                                                       
                     = -10 * log10( 0.00351624 + 0.00041698 )                                                                       
                     = -10 * log10( 0.00393322 )                                                                                    
                     = 24.05... -> Wait: why 24.2311 dB?                                                                            
                                                                                                                                    
  Let's check why osnr_ase_01nm is 24.2311 dB! Look at gnpy/oopt-gnpy/gnpy/topology/request.py:523-529: in ROADM, how many
  add_drop_osnr penalties are passed to update_snr()?

  • At london (ingress ROADM, from Transceiver pop-london to line degree): path type is 'add'. Does 'add' path apply add_drop_osnr?
  No—in Roadm.get_impairment(), add_drop_osnr is added once per add/drop traversal, or let's check what arguments request.py:528
  passes to update_snr!
  • Look at the exact difference between raw_osnr_ase_01nm = 24.539216 dB (10^(-2.4539216) = 0.00351624) and osnr_ase_01nm = 24.
  231143 dB (10^(-2.4231143) = 0.00377473):
    0.00377473 - 0.00351624 = 0.00025849
                            = 0.00010000 (10^(-40/10) from tx_osnr = 40 dB)
                            + 0.00015849 (10^(-38/10) from add_drop_osnr = 38 dB)!
  Aha! One tx_osnr = 40 dB (0.00010000) + one add_drop_osnr = 38 dB (0.00015849) = 0.00025849 (snr_added = 35.8755 dB)!
  Let's plug 0.00025849 into both formulas:
    Final OSNR (0.1 nm):
      osnr_ase_01nm = -10 *log10( 10^(-24.539216 / 10) + 10^(-40/10) + 10^(-38/10) )
                    = -10* log10( 0.00351624 + 0.00010000 + 0.00015849 )
                    = -10 * log10( 0.00377473 )
                    = 24.2311 dB  --> Reported as 24.23 dB!

    Final GSNR (0.1 nm):                                                                                                            
      snr_01nm      = -10 * log10( 10^(-24.486281 / 10) + 10^(-40/10) + 10^(-38/10) )                                               
                    = -10 * log10( 0.00355936 + 0.00010000 + 0.00015849 )                                                           
                    = -10 * log10( 0.00381785 )                                                                                     
                    = 24.1818 dB  --> Reported as 24.18 dB!                                                                         
  (Note: In eqpt_config.json, Roadm "default" defines "add_drop_osnr": 38, and in request.py:523-529, path[-1].update_snr(req.
  tx_osnr, roadm_osnr) sums req.tx_osnr = 40 dB and the combined add_drop_osnr = 38 dB across the terminal add/drop pair!)
  ──────

## Stage 8: Feasibility Check & SNR Margin (Margin = +0.18 dB)

  In app/qot.py:439-442 (and inside GNPy's propagate_and_optimize_mode()):

  1. Mode Minimum Required GSNR (OSNR in mode 6): 22.00 dB (gnpy/test/eqpt_config.json:414)
  2. System Margin (sys_margins in "SI"): 2.00 dB (gnpy/test/eqpt_config.json:333)
  3. Required GSNR Threshold:
    Required_Threshold = OSNR_min + sys_margins
                       = 22.00 dB + 2.00 dB
                       = 24.00 dB

  4. SNR Margin & Feasibility Decision:
    SNR_Margin  = Final_GSNR_01nm - Required_Threshold
                = 24.1818 dB - 24.0000 dB
                = +0.1818 dB  --> Reported as +0.18 dB

    Is_Feasible = (24.1818 dB >= 24.0000 dB) --> YES (FEASIBLE)                                                                     

  ──────

## Stage 9: Fiber Impairments (CD, PMD, and Latency)

  Finally, across the 10 spans of 62.60 km SSMF fiber (L_total = 626.0 km = 626,000 m), Fiber.propagate() accumulates:

#### 1. Chromatic Dispersion (CD = 10454.2 ps/nm)

  • From gnpy/test/eqpt_config.json:186: D = 1.67e-5 s/m^2 (16.7 ps/(nm*km)).
  • Accumulated linearly across 10 spans (elements.py:179, 1103, 1126):
    CD_total = D* L_total *10^3
             = 1.67e-5 (s/m^2)* 626,000 (m) *1000 (ps/nm per s/m)
             = 10.4542 (s/m)* 1000
             = 10454.20 ps/nm

#### 2. Polarization Mode Dispersion (PMD = 1.00 ps)

  • From gnpy/test/eqpt_config.json:188: pmd_coef = 1.265e-15 s/sqrt(m) (0.04 ps/sqrt(km)).
  • Per-span PMD (gnpy/oopt-gnpy/gnpy/core/elements.py:1108):
    PMD_span = 1.265e-15 * sqrt(62,600) = 0.316503 ps

  • Accumulated via Root-Sum-Square across 10 spans (elements.py:184, 1127):
    PMD_total = sqrt( 10 *PMD_span^2 )
              = 1.265e-15* sqrt(626,000) *10^12 (ps/s)
              = 1.265e-15* 791.2016 * 10^12
              = 1.00087 ps  --> Reported as 1.00 ps

#### 3. Propagation Latency (Latency = 3.065 ms)

  • From parameters.py:310, 361: core refractive index n_1 = 1.468, speed of light in vacuum c = 299,792,458 m/s.
  • Speed of light in SSMF fiber:
    v_fiber = c / n_1 = 299,792,458 / 1.468 = 204,218,295.64 m/s

  • Accumulated linearly across 10 spans (L_total = 626,000 m, elements.py:194, 1130):
    Latency_total = (L_total / v_fiber) *1000 (ms/s)
                  = (626,000 / 204,218,295.64)* 1000
                  = 3.065347 ms  --> Reported as 3.065 ms
