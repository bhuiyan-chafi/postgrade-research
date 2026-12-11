# About

We will change the current workflow to support more precise evaluation of E2E GSNR calculation using GNPy.

## Revision 1

Right now after selecting a final path from all parallel paths @helpers.py#425 we are sending it for quality of transmission. But with our new algorithmic approach we need the following information for a better calculation:

1. along with the path_node links we can pass "final_bitmap". The bitmap intersection can be extracted from the previous phase in a modular function "intersect_path_bitmaps()".
2. Once the bitmap is available within the "quality_of_transmission", we can use it for each operational mode QoT evaluation.
3. When each operational mode is evaluated in @qot.py#251 we extract their "cand_spacing" which is typically the bandwidth required to use that operational mode right? If we have that we have the probable bandwidth for our candidate channel.
4. Once "cand_spacing" is specified we can divide it by @enums.py#16 -> "min_slot_granularity" and determine number of slots.
5. then we have to final bitmap at this level. For each candidate operational mode we can find the starting point and determine the starting frequency and then compute the central frequency of the channel.
6. Then we can also take the baud-rate because it is available at this level and many other information that is required for the exact GNSR calculation for the operational mode.

This way, we can keep most of the codes unchanged and reused. As for fallback (what if exact bitrate not matched) we can do it in the next step. Let's do this first.

If we talk about the fall back now, it can happen in such cases at QoT level:

- the requested bitrate is higher than available
- the requested bitrate QoT didn't pass

I think in both cases we already handling it. I mean the codes are there to handle such cases.

## Revision 2

Let say the requested bitrate didn't pass and we received another operational mode that requires required_transceivers > 1. What are we doing at this phase? We are simply returning this number back to @helpers.py#486 and then calling "select_additional_paths()" in @helpers.py#305. From that function we receive additional paths. But this "select_additional_paths()" is also used in another phase of the algorithm to increase spectral efficiency. Let's not go till that far and stay within the GSNR calculation phase. What I want to do is:

1. if the required transceiver is more than 1, let say 2. I already do the calculation for path 1. Can we send the path node to "select_additional_paths()" and retrieve the additional paths and bring them in @qot.py#364 right after founding that we need more transceivers?
2. if we can do so, we can consecutively run each path for their actual GSNR calculation because We have the first path already calculated.

Now I know there are questions:

1. what if the new path has different intermediate links, then it doesn't become continuous to the previous one. Yes, that is true. In this case we have to send the path again for final bitmaps and then perform the same operations.
2. But if we have enough spectrum in the same path node links then we can simply run a loop for the calculation.
