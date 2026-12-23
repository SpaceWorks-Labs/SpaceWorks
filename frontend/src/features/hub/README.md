# hub

The product front page, the features catalogue and the shared site header and footer.

## Screens

Main components: `FeatureModulePage`, `FeaturesPage`, `HubLandingPage`, `AreasSection`, `DeskPreview`, `ExternalLink`,
`FaqSection`, `FeatureCoverage`, `HandoverScrolly`, `HandoverStory`, `HeroSection`, `HubAccount`, `HubFooter`,
`HubHeader`. 8 smaller components sit beside them.

## Routes

- `/about`: `AboutLandingGate`
- `/features`: `FeaturesPage`
- `/features/:module`: `FeatureModulePage`

## API and query keys

- Shared helpers: `logout`, `memberRequest`, `publicV1Request`.
- `queryKey` roots: `hub-account`, `public-config`.

## Who can see it

Public. The front page can be turned off by the operator (`HUB_LANDING_ENABLED`).
