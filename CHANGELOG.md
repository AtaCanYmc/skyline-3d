# Changelog

## [0.1.8](https://github.com/AtaCanYmc/skyline-3d/compare/v0.1.7...v0.1.8) (2026-12-31)


### Documentation

* **printing:** add the Sultanahmet test print ([#74](https://github.com/AtaCanYmc/skyline-3d/issues/74)) ([4968ca2](https://github.com/AtaCanYmc/skyline-3d/commit/4968ca2bc92a0e406e4b0b7a7d59bf7e89f917b2))

## [0.1.7](https://github.com/AtaCanYmc/skyline-3d/compare/v0.1.6...v0.1.7) (2026-12-31)


### Features

* report height sources, limit uploads and test on Python 3.15 ([#73](https://github.com/AtaCanYmc/skyline-3d/issues/73)) ([8d72dca](https://github.com/AtaCanYmc/skyline-3d/commit/8d72dcaeea560af3b3b5730bc73d9ffe884c2186))
* **skills:** add skills for AI assistants ([#70](https://github.com/AtaCanYmc/skyline-3d/issues/70)) ([d2b25dd](https://github.com/AtaCanYmc/skyline-3d/commit/d2b25dd0bdbcbfc2a1781c0675f3f1cbf0f632e1))


### Bug Fixes

* **inlays:** replace production asserts with explicit errors and expand tests ([#69](https://github.com/AtaCanYmc/skyline-3d/issues/69)) ([4cfa6d3](https://github.com/AtaCanYmc/skyline-3d/commit/4cfa6d384234bd8890a20adfb2f71b0e4234157b))


### Documentation

* add a deprecation policy and record the public interface ([#66](https://github.com/AtaCanYmc/skyline-3d/issues/66)) ([b897bdd](https://github.com/AtaCanYmc/skyline-3d/commit/b897bdd1b69bb64215c2dda9d99c9c0bc04b5ea1))
* **inlays:** add a test plate that shows which gap fits ([#72](https://github.com/AtaCanYmc/skyline-3d/issues/72)) ([9e7053f](https://github.com/AtaCanYmc/skyline-3d/commit/9e7053f6efb30257dbfaa5bf558a1d10e928aa59))
* **printing:** add the first test print ([#71](https://github.com/AtaCanYmc/skyline-3d/issues/71)) ([3e7db2a](https://github.com/AtaCanYmc/skyline-3d/commit/3e7db2abce9b03151f20a86ba5a0a2d5fe4b85a2))
* **roadmap:** drop the size presets ([#68](https://github.com/AtaCanYmc/skyline-3d/issues/68)) ([21ca364](https://github.com/AtaCanYmc/skyline-3d/commit/21ca36461ec8617a7578a463f4cba9ab475abfde))

## [0.1.6](https://github.com/AtaCanYmc/skyline-3d/compare/v0.1.5...v0.1.6) (2026-12-30)


### Features

* **api:** add a map page to choose, build and download a model ([#49](https://github.com/AtaCanYmc/skyline-3d/issues/49)) ([396a939](https://github.com/AtaCanYmc/skyline-3d/commit/396a939d0ec14766deeb8619b67a1ee50211afe8))
* **api:** add an HTTP API with background jobs and a Bruno collection ([#39](https://github.com/AtaCanYmc/skyline-3d/issues/39)) ([5548a49](https://github.com/AtaCanYmc/skyline-3d/commit/5548a4968746eef938cbe37c47e50eb078666102))
* **api:** isolate builds with limits and add a container image ([#46](https://github.com/AtaCanYmc/skyline-3d/issues/46)) ([1ed0fb0](https://github.com/AtaCanYmc/skyline-3d/commit/1ed0fb07f2b5d8ba233ab19064ea5c63d7f3447c))
* **api:** refuse large areas, stop running builds and record reference cities ([#42](https://github.com/AtaCanYmc/skyline-3d/issues/42)) ([1913ddd](https://github.com/AtaCanYmc/skyline-3d/commit/1913ddd5d284023c9b385d513b402871b1bab8f7))
* **docker:** publish the container image with each release ([#50](https://github.com/AtaCanYmc/skyline-3d/issues/50)) ([33f1079](https://github.com/AtaCanYmc/skyline-3d/commit/33f1079037061b22a6227de133bfe283d8828ee9))
* **inlays:** write layers as loose pieces for printers with one filament ([#52](https://github.com/AtaCanYmc/skyline-3d/issues/52)) ([1e61f2e](https://github.com/AtaCanYmc/skyline-3d/commit/1e61f2e9843c60793e543704264f5234d7dd6547))
* **normalize:** estimate missing heights from the known ones ([#45](https://github.com/AtaCanYmc/skyline-3d/issues/45)) ([0b839fb](https://github.com/AtaCanYmc/skyline-3d/commit/0b839fbb5e24636b8d0c6668665f9eed545d9284))
* show missing heights in the preview, add dry runs and file checks to the API ([#44](https://github.com/AtaCanYmc/skyline-3d/issues/44)) ([d076b4e](https://github.com/AtaCanYmc/skyline-3d/commit/d076b4e0fe576c02d0fbf6d6adcb5e600fd99288))


### Bug Fixes

* **api,worker:** validate finite limits and max_radius, normalize inspect content-type ([#51](https://github.com/AtaCanYmc/skyline-3d/issues/51)) ([feeb76f](https://github.com/AtaCanYmc/skyline-3d/commit/feeb76fc4e06bbce546a6026904c850517186d5b))
* **api:** reject area_name conflicts before geocoding and harden shutdown/expiry ([#41](https://github.com/AtaCanYmc/skyline-3d/issues/41)) ([94d67e1](https://github.com/AtaCanYmc/skyline-3d/commit/94d67e1c37da25ee47e7c959eff4686b9646d2c8))


### Documentation

* **cli:** add measured system requirements ([#48](https://github.com/AtaCanYmc/skyline-3d/issues/48)) ([a0d0078](https://github.com/AtaCanYmc/skyline-3d/commit/a0d00780e645b0b665206d041baf91cc1960968e))
* **github:** make the issue and pull request templates work and add discussion forms ([#65](https://github.com/AtaCanYmc/skyline-3d/issues/65)) ([187667a](https://github.com/AtaCanYmc/skyline-3d/commit/187667ad0335f912b7a2852a591a7ba4f904e55d))
* publish the guides as a searchable website and shorten the READMEs ([#54](https://github.com/AtaCanYmc/skyline-3d/issues/54)) ([5e0275b](https://github.com/AtaCanYmc/skyline-3d/commit/5e0275ba9664bd8db833ca1c4d5504cf55743d74))
* replace the Mermaid diagrams with SVG drawings ([#53](https://github.com/AtaCanYmc/skyline-3d/issues/53)) ([8fdcd9d](https://github.com/AtaCanYmc/skyline-3d/commit/8fdcd9dafc7f619ba24d8b304b178aca59789eab))
* **site:** use a larger model for the shared picture ([#43](https://github.com/AtaCanYmc/skyline-3d/issues/43)) ([508ffce](https://github.com/AtaCanYmc/skyline-3d/commit/508ffce525db5e2450131f04941db1ba4e76bec5))

## [0.1.5](https://github.com/AtaCanYmc/skyline-3d/compare/v0.1.4...v0.1.5) (2026-12-30)


### Features

* **core:** draw squares, pedestrian streets and rails, and keep map data ([#36](https://github.com/AtaCanYmc/skyline-3d/issues/36)) ([c380149](https://github.com/AtaCanYmc/skyline-3d/commit/c380149b8edc02cb7ce6ce42d59c2a3a0530ceb5))


### Bug Fixes

* **core:** harden data file atomic writes, damaged entries, completion and gap closing ([#38](https://github.com/AtaCanYmc/skyline-3d/issues/38)) ([993721b](https://github.com/AtaCanYmc/skyline-3d/commit/993721b315bcc931932578c41290394d67895254))


### Documentation

* add guides for the command line and the MCP server ([#35](https://github.com/AtaCanYmc/skyline-3d/issues/35)) ([b4e843d](https://github.com/AtaCanYmc/skyline-3d/commit/b4e843db4b5dd573069810dd73074885f67893be))
* **roadmap:** add measured gaps in streets, rails and tunnels ([#34](https://github.com/AtaCanYmc/skyline-3d/issues/34)) ([bf5f3c9](https://github.com/AtaCanYmc/skyline-3d/commit/bf5f3c95d16ce02fb5f6dd8b1ddbb334efa1def9))
* **site:** make the website and the package easier to find ([#37](https://github.com/AtaCanYmc/skyline-3d/issues/37)) ([8b3f7c1](https://github.com/AtaCanYmc/skyline-3d/commit/8b3f7c1dcc38373e792799a329db1974ce5cb1c7))
* **site:** show current features and start with the guided setup ([#32](https://github.com/AtaCanYmc/skyline-3d/issues/32)) ([74a4109](https://github.com/AtaCanYmc/skyline-3d/commit/74a4109246d14ab9ac0d9ed5af6323f62a6044f0))

## [0.1.4](https://github.com/AtaCanYmc/skyline-3d/compare/v0.1.3...v0.1.4) (2026-12-30)


### Features

* add option groups, type information, shell completion and a command builder ([#31](https://github.com/AtaCanYmc/skyline-3d/issues/31)) ([95e49f2](https://github.com/AtaCanYmc/skyline-3d/commit/95e49f2fb8984fdf7e55572a9b0487c5f572d1d3))
* **cli:** add a guided start, dry runs, progress and a recipe schema ([#30](https://github.com/AtaCanYmc/skyline-3d/issues/30)) ([cddb24a](https://github.com/AtaCanYmc/skyline-3d/commit/cddb24aeadb4abeaee32f90004f160fbdfb2bb10))
* **core:** fit tiles to the printer and label more models ([#29](https://github.com/AtaCanYmc/skyline-3d/issues/29)) ([e055660](https://github.com/AtaCanYmc/skyline-3d/commit/e0556603d7510bd40c0a56b2a2b41c06b16a1b1b))
* **core:** use the border of a named district as the base ([#27](https://github.com/AtaCanYmc/skyline-3d/issues/27)) ([25e2cd6](https://github.com/AtaCanYmc/skyline-3d/commit/25e2cd6ee4b1da96657ec1a303c244c08c2e246c))

## [0.1.3](https://github.com/AtaCanYmc/skyline-3d/compare/v0.1.2...v0.1.3) (2026-12-30)


### Features

* **core:** add place names, GPX routes, highlighted buildings and rotation ([#21](https://github.com/AtaCanYmc/skyline-3d/issues/21)) ([e943a0c](https://github.com/AtaCanYmc/skyline-3d/commit/e943a0c56c49c2c773b46ffb6a4c3bc5e0c7a5fa))
* **core:** add TOML recipes, batch builds and tiles ([#24](https://github.com/AtaCanYmc/skyline-3d/issues/24)) ([0375fca](https://github.com/AtaCanYmc/skyline-3d/commit/0375fca23aef3c490e27a7e8665d2ca30a262d47))
* **core:** use an area as the base and add marks to the frame ([#23](https://github.com/AtaCanYmc/skyline-3d/issues/23)) ([0b0535d](https://github.com/AtaCanYmc/skyline-3d/commit/0b0535dfb8db4a0afa1459578cb33ad65387cbcb))


### Bug Fixes

* **core:** harden places, tiles, area, recipes and enforce 85% coverage ([#25](https://github.com/AtaCanYmc/skyline-3d/issues/25)) ([04cddfb](https://github.com/AtaCanYmc/skyline-3d/commit/04cddfb106a573a6557a12d28ba23bc0f9dc9d6b))


### Documentation

* refresh the roadmap, coverage threshold and site for 0.1.3 ([#26](https://github.com/AtaCanYmc/skyline-3d/issues/26)) ([1ec1cb1](https://github.com/AtaCanYmc/skyline-3d/commit/1ec1cb1cd8d1d7e2d244b74a1070cd3a0cfc77f3))

## [0.1.2](https://github.com/AtaCanYmc/skyline-3d/compare/v0.1.1...v0.1.2) (2026-12-29)


### Features

* **core:** add 3D previews, print checks and an engraved credit ([#19](https://github.com/AtaCanYmc/skyline-3d/issues/19)) ([5c31bea](https://github.com/AtaCanYmc/skyline-3d/commit/5c31beae3b6a1d2e7f4edbf41bbdc6405944a7c6))
* **core:** add building parts, roof shapes, bridges and download retries ([#17](https://github.com/AtaCanYmc/skyline-3d/issues/17)) ([1efe020](https://github.com/AtaCanYmc/skyline-3d/commit/1efe0208f858613dc27c0de1951a5d741c741dd9))
* **core:** add terrain from Copernicus elevation data ([#18](https://github.com/AtaCanYmc/skyline-3d/issues/18)) ([1f48c0a](https://github.com/AtaCanYmc/skyline-3d/commit/1f48c0a60507a0633dad2868b52894c3e699cb39))
* **core:** fill plate corners and color layered 3MF files ([#16](https://github.com/AtaCanYmc/skyline-3d/issues/16)) ([109730f](https://github.com/AtaCanYmc/skyline-3d/commit/109730f2343b80eeb607048d03f46d69ed9cd357))
* **core:** horizon mode, sea, frame, label and wall mount ([#13](https://github.com/AtaCanYmc/skyline-3d/issues/13)) ([018d6b2](https://github.com/AtaCanYmc/skyline-3d/commit/018d6b2dbc3203406b8513d48c75cb6915ce8319))


### Bug Fixes

* **core:** harden terrain, roofs, coastline, previews and validation edge cases ([#20](https://github.com/AtaCanYmc/skyline-3d/issues/20)) ([a2f3a74](https://github.com/AtaCanYmc/skyline-3d/commit/a2f3a741190260032123920a381c50b07670f86b))


### Documentation

* **roadmap:** rebuild the roadmap around measured data ([#15](https://github.com/AtaCanYmc/skyline-3d/issues/15)) ([7cb9569](https://github.com/AtaCanYmc/skyline-3d/commit/7cb9569a50a7cc39128b1dcbcdb1e5a7ae541431))

## [0.1.1](https://github.com/AtaCanYmc/skyline-3d/compare/v0.1.0...v0.1.1) (2026-12-29)


### Features

* add skyline-3d CLI for printable city block models ([8e40278](https://github.com/AtaCanYmc/skyline-3d/commit/8e402787e19c5bb91fc20650731ba30e7a77d735))
* add water, park, and road layers with multi-object 3MF and SVG preview ([#4](https://github.com/AtaCanYmc/skyline-3d/issues/4)) ([752afa3](https://github.com/AtaCanYmc/skyline-3d/commit/752afa3d4e665d8bc43a9df2b6e843d7f491055c))
* **release:** publish to PyPI automatically and extend the Makefile ([#12](https://github.com/AtaCanYmc/skyline-3d/issues/12)) ([d68c945](https://github.com/AtaCanYmc/skyline-3d/commit/d68c94532f4452356caa8575b41a685fc3e81636))


### Bug Fixes

* harden 3MF, OSM parsing and cache; split into core, cli and mcp ([#5](https://github.com/AtaCanYmc/skyline-3d/issues/5)) ([ba76c74](https://github.com/AtaCanYmc/skyline-3d/commit/ba76c74b1bcbab9af15d0b38ccca9124866abc86))
* harden geometry, osm parsing, and enforce 80% test coverage ([#3](https://github.com/AtaCanYmc/skyline-3d/issues/3)) ([94e3982](https://github.com/AtaCanYmc/skyline-3d/commit/94e3982bbe844389172856311a9654679be78cff))
* **osm:** derive cache key from the Overpass query ([#2](https://github.com/AtaCanYmc/skyline-3d/issues/2)) ([bcf5f6b](https://github.com/AtaCanYmc/skyline-3d/commit/bcf5f6b886a453041c29e852cbf5a78915ef26e2))


### Documentation

* expand roadmap with premium print cause-effect matrix and add Makefile ([#6](https://github.com/AtaCanYmc/skyline-3d/issues/6)) ([d86d045](https://github.com/AtaCanYmc/skyline-3d/commit/d86d045a7eeea0d07bba2169ccf91a861b768a3d))
* make English the default documentation language ([#11](https://github.com/AtaCanYmc/skyline-3d/issues/11)) ([db5e5f9](https://github.com/AtaCanYmc/skyline-3d/commit/db5e5f954ebe3620800e3612ef9c69f6921a5b14))
* rewrite README and guides, add bilingual project site ([#10](https://github.com/AtaCanYmc/skyline-3d/issues/10)) ([4c8ca1d](https://github.com/AtaCanYmc/skyline-3d/commit/4c8ca1d3ba006cb9ecd488dbf47539c73c586e31))
