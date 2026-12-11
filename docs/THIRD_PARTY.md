# Third-party notices

AgentTrace source is available under the [MIT License](../LICENSE). Third-party software and fonts retain their upstream licenses.

## Browser distribution

`npm run build` in `apps/web` collects the notices for packages in the emitted bundle, adds the licensed font files and Vite's runtime module preload helper, and writes `dist/assets/third-party-notices.txt`. The running application serves the complete notice at `/assets/third-party-notices.txt`. The build uses the actual installed package versions and license texts.

| Browser component | License |
| --- | --- |
| Inter variable and IBM Plex Mono via Fontsource | SIL Open Font License 1.1 |
| Lucide icons | ISC, with MIT terms for Feather-derived portions |
| React, React DOM, Scheduler, and React Router | MIT |
| Vite module preload helper | MIT |

The generated notice is authoritative for the packages and versions shipped by a given build. [Inter package](https://fontsource.org/fonts/inter) · [IBM Plex Mono package](https://fontsource.org/fonts/ibm-plex-mono) · [SIL Open Font License](https://openfontlicense.org/open-font-license-official-text/) · [Lucide notice](https://lucide.dev/license)

## Python runtime

The application and SDK install dependencies separately from AgentTrace's source. Preserve each distribution's license files, including its `.dist-info/licenses/` directory when present. The lockfiles record the resolved versions, and installed distribution metadata supplies the license files for a specific platform.

| Runtime dependency | License and upstream source |
| --- | --- |
| `certifi` | MPL-2.0. The unmodified Python distribution includes its notice and the Mozilla-derived CA bundle. [Certifi source](https://github.com/certifi/python-certifi) · [Mozilla MPL FAQ](https://www.mozilla.org/en-US/MPL/2.0/FAQ/) |
| `psycopg` and `psycopg-binary` | LGPL-3.0-only. The unmodified wheels supply their notices. The binary wheel packages the client libraries it needs. Check the notices and source for the distributed platform wheel when redistributing the image. [Psycopg source](https://github.com/psycopg/psycopg) · [Binary installation docs](https://www.psycopg.org/psycopg3/docs/basic/install.html#binary-installation) · [LGPL text](https://www.gnu.org/licenses/lgpl-3.0.html) |
