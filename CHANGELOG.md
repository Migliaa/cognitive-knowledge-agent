# Changelog

All notable changes follow [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added

- Client for the local ActivityWatch API that reads window and browser events for a time range, accepting only addresses of this machine and counting invalid events.
- Assignment of a site to browser window events from the web watcher's titles and times, leaving ambiguous events without one.
- Aggregation of events into work sessions with per-page times, optional grouping by site and a report of the discarded time.
- Test map in `TESTS.md`, checked by the test suite, linking each guaranteed property to its tests.

### Changed

- Development workflow: feature specs aim for 5–12 requirements, the pull request template asks for a short description with collapsible evidence, and CodeRabbit reviews are less verbose.
