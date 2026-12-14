<!-- The tutorial of the tool: a doc page outside it, found where the configuration says, shown in its window. Parent document: dmt_impl.md -->

# The Tutorial: Design

The tool is explained to whoever uses it by a **doc page kept outside it**: the doc page `db-migration-doc` beside this repository (a repository of its own), its portal **Tutorial** (`@react-doc-apps/db-migration-doc/.doc-page/comp-mdx/diagrams/README.md#the-tutorial`): chapters, each its words and an animated figure. The tool shows it in its window; it never builds it in, reads it or copies anything of it. The two are coupled by a place and a name alone:

<!--renderComp=DiagramText-->
```text
config.yaml of the data folder                     db-migration-doc (another repository)
  tutorial.sourceList   places, tried in order  ──►  served (react-doc dev, launch-dev db-mig-doc)
    http://localhost:45182                           or built (react-doc build … --out db-migration-doc-build)
    ../db-migration-doc-build                        its portals: Console (for whoever makes figures),
  tutorial.portal       tutorial  ─── by name ──►                 Tutorial (for whoever uses the tool)
        │
        ▼
backend  tutorial/find      the first place that answers, what was tried before it
         GET /tutorial/…    the files of a static build, for a frame (an http origin)
        │
        ▼
app      the header line's Tutorial: a large dialog, the portal in a frame, in the app's language;
         nothing found: an error naming every place tried and why, and how to give one
```

It follows the principle of the model, **depend by name, and tolerate what is not found** ([dmt_core_principle.md](dmt_core_principle.md#the-model)): what the tool takes from outside is named (a place, a portal by its name), what is not found is said, and the rest of the tool goes on. Nothing of the tool needs the tutorial to run.

## Where it is

`tutorial.sourceList` of the configuration ([dmt_impl_config.md](dmt_impl_config.md)) is a list of places, tried in order; the first that answers is shown:

| a place | what it is | it answers when |
| --- | --- | --- |
| `http://…`, `https://…` | a page served: the doc page by react-doc's development server (`launch-dev db-mig-doc`, 45182), or a site it is published on | a page answers there within 1.5 s |
| a folder | a static build of the doc page (`react-doc build db-migration-doc --out {folder}`; `launch-dev db-mig-doc --build {folder}`) | it holds `index.html` |
| a `.html` file | the one html file of a build (`--out {file}.html`) | it exists |

A path is absolute, `~/…`, or relative to the repository (the folder holding `app/` and `backend/`), as `reactDoc.pathCandidateList` is. The default is the doc page served beside the tool, then a build beside this repository's folder: `[http://localhost:45182, ../db-migration-doc-build]`.

`tutorial.portal` names the portal shown, by its name (`tutorial`): react-doc opens the one portal of the page with that name (`@react-doc/main/doc_page_impl_portal.md#the-address`), so the tool knows nothing of the object providing it. An id (`frontend:{object}/{name}`) is taken too. A name no portal of the page has is said by the page itself in the frame (*No portal of this page is named …*).

## The backend

`dmt/docpage/tutorial.py`, the api `tutorial/find` (`dmt/api/api_tutorial.py`, no project):

- `tutorial_find()` tries the places in order and answers `{ isFound, found: { source, kind, location, path }, portal, triedList: [{ source, kind, location, why }] }`. `kind` is `url`, `build` or `file`; `path` is where the window opens it: the url itself, or the route of the transport for a build. **No place answering is an answer, not an error** (`isFound: false`): the app says it.
- **A static build is served by the http transport** at `GET /tutorial/{path}` (`dmt/api/transport.py`): the files of the first build or html file found, with their media types, `/tutorial/` alone its `index.html`; a path leaving the build, or naming nothing, is answered `404` in the one shape. The Rust version of the app finds and serves it the same way (rust-core `tutorial.rs`, rust-backend `serve.rs`). A frame opens it without the token the apis ask for: it is a published doc page, read only, bound to `127.0.0.1` as the transport is. A build opened from a file would have no http origin, and the page of the app in a browser could not frame it.

## In the app

`app/frontend/src/view/Tutorial.jsx` (the dialog `tutorial`), opened by **Tutorial** in the header line ([The header line](dmt_impl_ui.md#the-header-line)):

- A large detail dialog (`DetailDialog isLarge`), the portal in a frame filling it. The frame's address is the place found with `portal={tutorial.portal}` and the app's language as the place inside the portal (`at=?lang=ja`), so the tutorial's own words follow the app; a language changed while it is open loads it again. Over it: where it is shown from, **Look again** (asks the backend anew: a page started meanwhile), **Open on its own** (a window of its own in the app, a tab in a browser).
- **Nothing found**: the error, the places tried with what each would be and why it did not answer (`DataTable`), and what to do: serve the doc page, build it where a place names, or name where it is.

The words are the app's (`t()`, their Japanese in `i18n-ja-core.js`); the words of the chapters are the doc page's.

## Delivering it

A build of the app does not carry the tutorial. A test machine is given one by building the doc page there or beside the build (`--out` a folder a place names), or by naming a site serving it ([TODO](dmt_impl_TODO.md#tutorial-delivery)).

## Tests

`tests.test_tutorial`: the first place answering and what was tried before it, none answering said and not refused, wrong settings refused, a build served at `/tutorial/` without a token and nothing outside it. `tests.test_config` holds the settings and their defaults.
