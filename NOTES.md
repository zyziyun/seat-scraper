# UCLA Schedule of Classes: endpoint investigation

Status as of 2026-08-16. Two of the three steps are verified working. The third
returns data but not yet for the course we asked for. That last unknown is the
open task.

All requests below were made at 1 per second with a descriptive User-Agent.
`https://sa.ucla.edu/robots.txt` returns 404, so no crawl rules are declared.

## How the page actually works

`https://sa.ucla.edu/ro/public/soc` is a JavaScript app. Fetching it gives a
518 KB shell with no course data. The data arrives through XHR calls made by two
bundles:

- `https://sa.ucla.edu/ro/bundles/registrar/socjs`
- `https://sa.ucla.edu/ro/bundles/registrar/searchEnrollmentjs`

Reading those two files is how every endpoint below was found. The controller
base path is `https://sa.ucla.edu/ro/Public/SOC`. Note the capitalisation:
`/ro/ClassSearch/Public/SOC` returns 404.

## Term codes

From the term `<select>` on the search page:

| Code | Term |
|---|---|
| `26F` | Fall 2026 |
| `27W` | Winter 2027 |
| `27S` | Spring 2027 |

## Step 1: search form parameters

`GET /ro/Public/SOC/Results` takes `t`, `sBy`, `subj`, `catlg`, `cls_no`. This
returns another shell, so it is not useful directly, but it confirms the
parameter names.

## Step 2: course list. VERIFIED WORKING

```
POST https://sa.ucla.edu/ro/Public/SOC/Results/GetCourseTitlesPage
Content-Type: application/json
X-Requested-With: XMLHttpRequest
```

Body, note that `model` is a JSON string nested inside JSON:

```json
{
  "search_by": "subject",
  "model": "{\"term_txt\":\"Fall\",\"term_year_txt\":\"2026\",\"term_cd\":\"26F\",\"ses_grp_cd\":\"%\",\"class_no\":null,\"crs_catlg_no\":null,\"subj_area_cd\":\"COM SCI\",\"subj_area_name\":\"Computer Science\",\"class_prim_act_fl\":\"y\"}",
  "filterFlags": "{}",
  "isFilter": false
}
```

Response is JSON with two keys, `PreEnrollValidationPartialViewData` and
`ClassPartialViewData`. The second is an HTML fragment, about 30 KB for COM SCI,
containing every course in the subject area. There is also a
`<input id="pageCount" value="3">`, so results are paginated.

Each course appears with an inline script carrying its model:

```html
<div class="row-fluid class-title" id="COMSCI0032">
  <h2 class="head"><button id="COMSCI0032-title">32 - Introduction to Computer Science II</button></h2>
</div>
<script>
Iwe_ClassSearch_SearchResults.AddToCourseData("COMSCI0032", {
  "Term": "26F",
  "SubjectAreaCode": "COM SCI",
  "CatalogNumber": "0032    ",
  "IsRoot": true,
  "SessionGroup": "%",
  "ClassNumber": "%",
  "SequenceNumber": null,
  "Path": "COMSCI0032",
  "MultiListedClassFlag": "n",
  "Token": "MDAzMiAgICBDT01TQ0kwMDMy"
});
</script>
```

Parse these with a regex on `AddToCourseData\("([^"]+)",(\{.*?\})\);`.

Two things to notice. `CatalogNumber` is space padded to 8 characters, and that
padding matters. `Token` is base64: `MDAzMiAgICBDT01TQ0kwMDMy` decodes to
`0032    COMSCI0032`, which is the padded catalog number followed by the path.

## Step 3: seat counts. RESPONDS, BUT NOT FOR THE REQUESTED COURSE

```
POST https://sa.ucla.edu/ro/Public/SOC/Results/GetCourseSummary
Content-Type: application/json
X-Requested-With: XMLHttpRequest
```

Body:

```json
{
  "model": "<the course model from step 2, as a JSON string>",
  "FilterFlags": "{}",
  "IsMultiListedTitles": "false"
}
```

Returns 200 with an 8.7 KB HTML fragment, and **the fragment does contain
exactly the data this project needs**:

```
Lec 1  Open  168 of 200 Enrolled  32 Spots Left  0 of 10 Taken
```

That maps directly onto the schema: `seats_taken` 168, `seats_total` 200,
`waitlist_taken` 0, `waitlist_total` 10, `status` Open.

Section level ids in the fragment are also clean and give the class id:

```
260636200_MGMT0159-status_data
260636200_MGMT0159-waitlist_data
260636200_MGMT0159-enroll
```

### The open problem

Every call returns **Management 159**, regardless of which course model is sent.
Three variations were tried and all returned the identical MGMT 159 response:

1. COM SCI 32 model and token
2. COM SCI 31 model and token
3. The full browser sequence with a cookie jar: load `/ro/public/soc`, then
   `GetCourseTitlesPage`, then `GetCourseSummary`, sharing cookies and sending a
   `Referer`

So the server is not reading the course out of the `model` we send. Something
else selects the course. Candidates, in order of likelihood:

- **`FilterFlags` is wrong.** We send `"{}"`. The real value comes from
  `Iwe_ClassSearch_Filter.flags`, which is a populated object. The server may be
  falling back to a default when the flags do not parse into what it expects.
- **`IsMultiListedTitles` is wrong.** The page reads it from
  `$("#isMultiListedTitles").val()`, and that input was not found in the
  fragment we captured. It may need to come from the search response.
- **An earlier call is required.** `Results/GetFilters` runs before
  `GetCourseTitlesPage` in the real flow and may be what puts the search into
  server side session state.

### How to settle it

Do not guess. Open the site in Chrome, open DevTools, Network, filter to
Fetch/XHR, and expand one course. Copy the `GetCourseSummary` request as cURL,
run it verbatim, confirm it returns that course, then remove one header or field
at a time until it breaks. The field that breaks it is the answer.

`Results/GetFilters` is the first thing to add, because it is the one step in the
real sequence that we skipped.

## Other endpoints seen, not needed yet

```
/Results/GetFilters
/Results/ExpandedFilter
/Results/GetSelectedPanel
/Results/CourseTitlesView
/Results/ClassDetailTooltip
/Public/Search/GetSimpleSearchData     redirects to /error without auth
/Public/Search/SearchByInstructor
/Search/SearchByIndividualStudySubjects
```

Everything under `/Enrollment/` requires login. Stay away from it.

## Manners

- 1 request per second, minimum
- Descriptive User-Agent with a contact email
- One `requests.Session()` so connections are reused
- Cache the course list. It changes rarely. Only seat counts need 15 minute
  polling.
- Never touch anything behind a login
