> **Update 2026-12-03 (v3.3.0): Trade Me alert e-mails are live.** The owner chose method 5 (their own saved-search
> alert e-mails in a dedicated Gmail, read over IMAP).
> - The server never requests trademe.co.nz and never opens or resolves the `link.mail.trademe.co.nz` tracking links;
>   they are kept as received for the owner to tap.
> - Only genuine alerts are processed: Trade Me sender, alert subject, and Gmail Authentication-Results with DKIM or
>   DMARC pass for trademe.co.nz.
> - Processed alerts are labelled `CarFinder/Processed` and archived.
> - After 30 days they may be moved to Trash; this is dry-run by default and nothing is ever deleted permanently.
> - Such cars are at most "potential": availability cannot be re-checked, and freshness is 26 h from the alert.
> - Coverage is limited to what the owner's saved searches send (up to about 10 listings per e-mail).
> - **10 listings per e-mail (2026-12-03):** Trade Me puts at most 10 listings in each saved-search alert e-mail.
>   The owner's search lists 2,864 cars on the website, but its daily e-mail shows 10.
>   - The app reads every alert from any number of saved searches and merges overlaps, with no daily limit.
>   - Coverage still stays partial. The practical lever is more, narrower saved searches (by make, model or price
>     range); the owner creates these on Trade Me.
> - **Official API re-checked 2026-12-03** (developer.trademe.co.nz, read directly):
>   - "Registering an application": "From 10 April 2026 application registration for API access for Marketplace is
>     limited to in-trade sellers only"; all applications need Trade Me's approval.
>   - "Business rules": "Our data is not to be combined or presented alongside listings from other sites, or used in
>     data mining, data aggregation systems, price comparison services…". This app shows Trade Me cars next to
>     dealer cars, which is exactly such a combination.
>   - "Get started": the Motors REST API is offered to car dealers and vehicle-management-system integrators
>     (motorsapi@trademe.co.nz), not to buyers.
>   - **Conclusion:** a full initial inventory plus incremental collection through the official API is not available
>     to this app without Trade Me's written permission for this specific use. The permission request in
>     docs/PERMISSION_REQUESTS.md §1 remains the only route; the owner sends it.
>   - Scraping the website is not used and never will be.
> - The text below is the original 2026-11-30 investigation, kept for the record.

# Trade Me Motors — integration report

_Investigated 2026-11-30 (NZDT). Status: **no authorised automated Trade Me integration exists yet.** The app does not
claim to search Trade Me. A permission request is prepared (docs/PERMISSION_REQUESTS.md) and is waiting for the owner
to send it. "Technically possible" is kept separate from "permitted" throughout._

## Methods investigated

| # | Method | Exists? | Permitted for this use? | Evidence (read 2026-11-30 unless noted) | Status |
|---|---|---|---|---|---|
| 1 | **Official REST API — Used Motors Search** `GET https://api.trademe.co.nz/v1/Search/Motors/Used` | Yes. It filters by region, price, year and odometer, and returns ListingId, Title, price and region | **No, not without approval** | API reference: "Requires Authentication? Yes". Without credentials the live API returns HTTP 401: "This API requires that you supply your application credentials". API Terms: "Public, unregistered, access to the API is restricted to our Catalogue methods… you must register your application with us and have it approved… the purpose you provide will define your application's Approved Purpose". Use cases page: "It is not available for personal or non-commercial use"; it will generally not support "Personal or non-commercial use, including casual selling, price monitoring, and buyer-side tools", "Exporting or scraping Trade Me data" or "Combing or presenting Trade Me data alongside listings from other sites". Registering an application page: "From 10 April 2026 application registration for API access for Marketplace is limited to in-trade sellers only." | **Blocked: needs Trade Me's written approval.** Request drafted, not sent |
| 2 | Trade Me **Motors REST API for dealers** (motorsapi@trademe.co.nz) | Yes, per the Get Started page: "If you are a car dealer or vehicle management system integrator, contact us… to get information about our Trade Me Motors Rest API" | Not applicable: it is for dealers managing their own stock, not buyers | developer.trademe.co.nz/getting-started | Not applicable; the request asks about any personal-use alternative |
| 3 | **DealerBase / motor-vehicle data terms** | Product exists (DealerBase) | **No**: secondary sources report that the DealerBase terms forbid users to "automatically or programmatically extract data or Output" | Search-engine summary of the official terms; not read directly (see note) | Not usable |
| 4 | **Website automation (scraping)** | Technically possible | **No** | robots.txt: `Disallow: /a/*listing/` (listing pages) and search parameters. Site terms (via search snippets of the official page, see note) prohibit "robots, spiders, scrapers, or other unauthorised automated means" and manual harvesting without express permission | **Not used and never will be** |
| 5 | **Saved search (Favourites) e-mail alerts** processed from the owner's own Gmail | Yes: daily, every 3 days or weekly; Motors saved searches are supported (API docs list these frequencies) | **Unclear.** No Trade Me statement allowing or forbidding automated processing of one's own alert emails was found. Emails also show only "a preview of up to 10 listings" (search snippet of the help page), so they can never give full coverage | developer.trademe.co.nz favourite-methods; help page via search snippets | **Not implemented, pending the owner's legal decision and/or Trade Me's confirmation** (asked in the request). Without that permission, building it would also mean the app reads the owner's mailbox |
| 6 | **Licensed third-party feeds / aggregators** | None found offering Trade Me listing data for buyer-side personal use. The API terms forbid resupply of Trade Me data without Trade Me's consent | No | API Terms (resupply requires consent) | No legitimate provider identified |
| 7 | **Dealer inventory cross-reference** (dealers that also list on Trade Me) | Possible where a dealer's own site permits automation | Only for those dealers | 2 Cheap Cars (permitted) lists the same stock that it may also advertise on Trade Me; Toyota/Lexus NZ dealers prohibit automation | Partly in place (2 Cheap Cars). This is dealer data, **not** Trade Me data. Private sellers are not covered |
| 8 | **User-submitted listing URL** (manual import, Android share fallback) | Implemented: `POST /api/v1/imports` | Yes. The app **does not fetch** the Trade Me page; it stores only what the owner typed and previews equipment from the knowledge DB | backend/acf/imports.py, tests in test_api.py | **Working (backend).** No Android share-sheet UI yet. Imports never appear in the active lists or the email |

**Note on help.trademe.co.nz.** The help centre answers automated clients with a Cloudflare challenge (HTTP 403 "Just a moment…"). That was not bypassed. The site-terms and favourites-email quotes above come from search-engine snippets of those official pages. The owner can confirm them in a browser:
- https://help.trademe.co.nz/hc/en-us/articles/360007001532-Trade-Me-site-terms-and-conditions
- https://help.trademe.co.nz/hc/en-us/articles/360026204672-Favourite-searches-categories-or-sellers

## Architecture prepared
- The provider registry records `trademe` as **unavailable**, with its reasons and evidence (`/api/v1/providers`). No Trade Me adapter is active.
- The intended adapters are TradeMeOfficialAPIProvider, TradeMeEmailProvider, TradeMeLicensedFeedProvider and TradeMeDealerFeedProvider.
  - They are deliberately **not written** as live code: no permitted access exists to develop and test them against, and untestable stubs would be misleading.
  - The modular `Provider` contract (`backend/acf/providers/base.py`) means any of them can be added once access is authorised. Everything downstream (validation, dedup, knowledge, classification, email) already works for any provider.
- TradeMeManualImportProvider corresponds to the implemented manual import (#8).

## Coverage
**Actual Trade Me coverage: 0 %** (neither private sellers nor dealers). Dealer stock that also appears on Trade Me is covered only where that dealer's own website is a permitted source (today: 2 Cheap Cars).

## Authorisation request
- Draft: docs/PERMISSION_REQUESTS.md §1, addressed to motorsapi@trademe.co.nz and api@trademe.co.nz.
- It covers: personal purchase search; non-competing; no advertising, resale, bulk redistribution, bidding or purchasing; direct links back to Trade Me; limited fields; once-daily, low-volume use within rate limits and retention rules.
- It asks for limited read-only API approval, a limited feed, or permission to process the owner's own saved-search emails.
- **Status: prepared, not sent** (the owner must send it from their own account).

## Next actions
1. Owner: send the request (and optionally confirm the two help pages in a browser).
2. If Trade Me approves API access: implement TradeMeOfficialAPIProvider within the Approved Purpose (OAuth consumer key held as a server secret), plus validation through the API's listing status. Then run live tests.
3. If Trade Me approves email processing: implement TradeMeEmailProvider (Gmail API/IMAP with a dedicated, revocable credential). It would collect ListingId, title, price and URL from alerts and mark them "availability unknown" until verified by a permitted method.
4. Otherwise, use the manual import (#8) for individual Trade Me cars the owner finds while browsing.
