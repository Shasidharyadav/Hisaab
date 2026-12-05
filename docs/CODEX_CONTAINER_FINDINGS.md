# Container vulnerability register

OSV Scanner 2.7.1, Linux amd64, Debian 13, `--all-vulns`. Evidence comes from
three saved images built by the corrected release audit at
`c830d29ffbee49bcbc2995721bc588bca2c2118a`. Both audit runs reported the same
79
unique advisory IDs across 183 binary-package/advisory matches. The table lists
every advisory ID and retains the affected binary package versions. The audit
JSON reports contain the full OSV affected ranges and metadata. [Corrected workflow and artifacts](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370891613) [First audit](https://github.com/Shasidharyadav/Hisaab/actions/runs/47370309539)

Each variant returned exit 1 for vulnerabilities. Counts per image at the
package/advisory level were 2 critical, 72 high, 89 medium, 14 low and 6 unscored.
No matched Debian 13 entry in this output listed a fixed version. Fix status
needs current upstream confirmation before release.

| Variant | Image ID | Reported bytes | CycloneDX components |
|---|---|---:|---:|
| cloud | `sha256:ec0e403f0dd9aaf063a3f9ce7ab429fd9bebfe2d15dc65d7b237523c32dee6df` | 103,658,352 | 3,038 |
| managed | `sha256:a181dece28c145aba19b6775e8c8ec943d69112d9fbe6df55d3102223d97da21` | 132,823,105 | 3,105 |
| local | `sha256:528ed281fcb68dad503a0212b7a3368954e59475d25f6cc369cf2d6cbbf72f6c` | 65,537,865 | 2,833 |

The exposure assessments below use the image entrypoint and application imports.
They establish component use only where stated. Advisory-specific reachability,
risk acceptance and removal of unused packages remain open. Existing mitigations
are non-root execution and loopback-only, read-only Compose. Apply the documented
network, ingress and IAM gates before production. The scanner result remains
blocking even where a source rates the advisory differently.

- **C library**. Python runs on the Debian C library. Exposure of the affected
  function remains unverified. Independently verify mitigation prerequisites and
  vendor status or evaluate a different supported image.
- **SQLite**. The Python SQLite path is used for local business data. The
  production gateway selects Firestore. Verify linkage and affected code paths
  per variant. Keep the mode boundary and evaluate an updated compatible library.
- **Other packages**. Scanner confirms installation. The app entrypoint starts
  Python and the inspected application does not document direct use of these
  affected code paths. Shared-library and tool reachability remain unverified.
  Review binary/linker dependencies, remove packages proven unnecessary, and
  retest the exact image before accepting residual risk.

Debian lists `CVE-2019-1010022` as unfixed for trixie, with urgency
`unimportant` and a note that upstream does not treat it as a security issue.
The tracker describes a mitigation bypass that requires a separate underlying
memory corruption issue. OSV recorded CVSS 9.8 on two binary packages from
glibc. The release gate keeps the advisory visible. [Debian tracker](https://security-tracker.debian.org/tracker/CVE-2019-1010022)

| Advisory and Debian evidence | Scanner severity | Affected binary packages and versions | Debian 13 fix in scan | Exposure assessment |
|---|---|---|---|---|
| [CVE-2019-1010022](https://security-tracker.debian.org/tracker/CVE-2019-1010022) | Critical 9.8 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2019-1010023](https://security-tracker.debian.org/tracker/CVE-2019-1010023) | High 8.8 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2026-119373](https://security-tracker.debian.org/tracker/CVE-2026-119373) | High 8.5 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-119374](https://security-tracker.debian.org/tracker/CVE-2026-119374) | High 8.5 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-119379](https://security-tracker.debian.org/tracker/CVE-2026-119379) | High 8.5 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-119586](https://security-tracker.debian.org/tracker/CVE-2026-119586) | High 8.5 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-76642](https://security-tracker.debian.org/tracker/CVE-2026-76642) | High 8.5 | `bsdutils 1:2.41.5-0+deb13u1`, `libblkid1 2.41.5-0+deb13u1`, `liblastlog2-2 2.41.5-0+deb13u1`, `libmount1 2.41.5-0+deb13u1`, `libsmartcols1 2.41.5-0+deb13u1`, `libuuid1 2.41.5-0+deb13u1`, `login 1:4.16.0-2+really2.41.5-0+deb13u1`, `mount 2.41.5-0+deb13u1`, `util-linux 2.41.5-0+deb13u1` | Unlisted | Other packages |
| [CVE-2026-54369](https://security-tracker.debian.org/tracker/CVE-2026-54369) | High 8.4 | `libacl1 2.3.2-2+b1` | Unlisted | Other packages |
| [CVE-2026-54371](https://security-tracker.debian.org/tracker/CVE-2026-54371) | High 8.4 | `libattr1 1:2.5.2-3` | Unlisted | Other packages |
| [CVE-2026-78408](https://security-tracker.debian.org/tracker/CVE-2026-78408) | High 7.9 | `bsdutils 1:2.41.5-0+deb13u1`, `libblkid1 2.41.5-0+deb13u1`, `liblastlog2-2 2.41.5-0+deb13u1`, `libmount1 2.41.5-0+deb13u1`, `libsmartcols1 2.41.5-0+deb13u1`, `libuuid1 2.41.5-0+deb13u1`, `login 1:4.16.0-2+really2.41.5-0+deb13u1`, `mount 2.41.5-0+deb13u1`, `util-linux 2.41.5-0+deb13u1` | Unlisted | Other packages |
| [CVE-2025-69720](https://security-tracker.debian.org/tracker/CVE-2025-69720) | High 7.8 | `libncursesw6 6.5+20250216-2`, `libtinfo6 6.5+20250216-2`, `ncurses-base 6.5+20250216-2`, `ncurses-bin 6.5+20250216-2` | Unlisted | Other packages |
| [CVE-2025-8941](https://security-tracker.debian.org/tracker/CVE-2025-8941) | High 7.8 | `libpam-modules 1.7.0-5`, `libpam-modules-bin 1.7.0-5`, `libpam-runtime 1.7.0-5`, `libpam0g 1.7.0-5` | Unlisted | Other packages |
| [CVE-2026-78410](https://security-tracker.debian.org/tracker/CVE-2026-78410) | High 7.8 | `bsdutils 1:2.41.5-0+deb13u1`, `libblkid1 2.41.5-0+deb13u1`, `liblastlog2-2 2.41.5-0+deb13u1`, `libmount1 2.41.5-0+deb13u1`, `libsmartcols1 2.41.5-0+deb13u1`, `libuuid1 2.41.5-0+deb13u1`, `login 1:4.16.0-2+really2.41.5-0+deb13u1`, `mount 2.41.5-0+deb13u1`, `util-linux 2.41.5-0+deb13u1` | Unlisted | Other packages |
| [CVE-2026-95619](https://security-tracker.debian.org/tracker/CVE-2026-95619) | High 7.7 | `gcc-14-base 14.2.0-19`, `libgcc-s1 14.2.0-19`, `libstdc++6 14.2.0-19` | Unlisted | Other packages |
| [CVE-2018-20796](https://security-tracker.debian.org/tracker/CVE-2018-20796) | High 7.5 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2019-9192](https://security-tracker.debian.org/tracker/CVE-2019-9192) | High 7.5 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2025-70873](https://security-tracker.debian.org/tracker/CVE-2025-70873) | High 7.5 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-82560](https://security-tracker.debian.org/tracker/CVE-2026-82560) | High 7.5 | `perl-base 5.40.1-6+deb13u1` | Unlisted | Other packages |
| [CVE-2026-9538](https://security-tracker.debian.org/tracker/CVE-2026-9538) | High 7.5 | `perl-base 5.40.1-6+deb13u1` | Unlisted | Other packages |
| [CVE-2026-137898](https://security-tracker.debian.org/tracker/CVE-2026-137898) | High 7.3 | `libpam-modules 1.7.0-5`, `libpam-modules-bin 1.7.0-5`, `libpam-runtime 1.7.0-5`, `libpam0g 1.7.0-5` | Unlisted | Other packages |
| [CVE-2026-54370](https://security-tracker.debian.org/tracker/CVE-2026-54370) | High 7.2 | `libacl1 2.3.2-2+b1` | Unlisted | Other packages |
| [CVE-2026-102010](https://security-tracker.debian.org/tracker/CVE-2026-102010) | High 7.0 | `gcc-14-base 14.2.0-19`, `libgcc-s1 14.2.0-19`, `libstdc++6 14.2.0-19` | Unlisted | Other packages |
| [CVE-2026-78409](https://security-tracker.debian.org/tracker/CVE-2026-78409) | High 7.0 | `bsdutils 1:2.41.5-0+deb13u1`, `libblkid1 2.41.5-0+deb13u1`, `liblastlog2-2 2.41.5-0+deb13u1`, `libmount1 2.41.5-0+deb13u1`, `libsmartcols1 2.41.5-0+deb13u1`, `libuuid1 2.41.5-0+deb13u1`, `login 1:4.16.0-2+really2.41.5-0+deb13u1`, `mount 2.41.5-0+deb13u1`, `util-linux 2.41.5-0+deb13u1` | Unlisted | Other packages |
| [CVE-2026-84243](https://security-tracker.debian.org/tracker/CVE-2026-84243) | High 7.0 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2026-54411](https://security-tracker.debian.org/tracker/CVE-2026-54411) | Medium 6.9 | `libpam-modules 1.7.0-5`, `libpam-modules-bin 1.7.0-5`, `libpam-runtime 1.7.0-5`, `libpam0g 1.7.0-5` | Unlisted | Other packages |
| [CVE-2026-119371](https://security-tracker.debian.org/tracker/CVE-2026-119371) | Medium 6.8 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-119372](https://security-tracker.debian.org/tracker/CVE-2026-119372) | Medium 6.8 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-119375](https://security-tracker.debian.org/tracker/CVE-2026-119375) | Medium 6.8 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-119376](https://security-tracker.debian.org/tracker/CVE-2026-119376) | Medium 6.8 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-119378](https://security-tracker.debian.org/tracker/CVE-2026-119378) | Medium 6.8 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-119591](https://security-tracker.debian.org/tracker/CVE-2026-119591) | Medium 6.8 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-16742](https://security-tracker.debian.org/tracker/CVE-2026-16742) | Medium 6.7 | `libsystemd0 257.13-1~deb13u1`, `libudev1 257.13-1~deb13u1` | Unlisted | Other packages |
| [CVE-2026-115455](https://security-tracker.debian.org/tracker/CVE-2026-115455) | Medium 6.5 | `gcc-14-base 14.2.0-19`, `libgcc-s1 14.2.0-19`, `libstdc++6 14.2.0-19` | Unlisted | Other packages |
| [CVE-2026-114690](https://security-tracker.debian.org/tracker/CVE-2026-114690) | Medium 6.2 | `gcc-14-base 14.2.0-19`, `libgcc-s1 14.2.0-19`, `libstdc++6 14.2.0-19` | Unlisted | Other packages |
| [CVE-2026-50813](https://security-tracker.debian.org/tracker/CVE-2026-50813) | Medium 6.1 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-56391](https://security-tracker.debian.org/tracker/CVE-2026-56391) | Medium 6.1 | `coreutils 9.7-3` | Unlisted | Other packages |
| [CVE-2026-56392](https://security-tracker.debian.org/tracker/CVE-2026-56392) | Medium 6.1 | `coreutils 9.7-3` | Unlisted | Other packages |
| [CVE-2026-114691](https://security-tracker.debian.org/tracker/CVE-2026-114691) | Medium 5.9 | `gcc-14-base 14.2.0-19`, `libgcc-s1 14.2.0-19`, `libstdc++6 14.2.0-19` | Unlisted | Other packages |
| [CVE-2026-121481](https://security-tracker.debian.org/tracker/CVE-2026-121481) | Medium 5.9 | `libssl3t64 3.5.10-1~deb13u1`, `openssl 3.5.10-1~deb13u1`, `openssl-provider-legacy 3.5.10-1~deb13u1` | Unlisted | Other packages |
| [CVE-2026-121757](https://security-tracker.debian.org/tracker/CVE-2026-121757) | Medium 5.9 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2026-121758](https://security-tracker.debian.org/tracker/CVE-2026-121758) | Medium 5.9 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2026-124024](https://security-tracker.debian.org/tracker/CVE-2026-124024) | Medium 5.9 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2026-15534](https://security-tracker.debian.org/tracker/CVE-2026-15534) | Medium 5.7 | `perl-base 5.40.1-6+deb13u1` | Unlisted | Other packages |
| [CVE-2022-0563](https://security-tracker.debian.org/tracker/CVE-2022-0563) | Medium 5.5 | `bsdutils 1:2.41.5-0+deb13u1`, `libblkid1 2.41.5-0+deb13u1`, `liblastlog2-2 2.41.5-0+deb13u1`, `libmount1 2.41.5-0+deb13u1`, `libsmartcols1 2.41.5-0+deb13u1`, `libuuid1 2.41.5-0+deb13u1`, `login 1:4.16.0-2+really2.41.5-0+deb13u1`, `mount 2.41.5-0+deb13u1`, `util-linux 2.41.5-0+deb13u1` | Unlisted | Other packages |
| [CVE-2026-102473](https://security-tracker.debian.org/tracker/CVE-2026-102473) | Medium 5.5 | `dash 0.5.12-12` | Unlisted | Other packages |
| [CVE-2026-15059](https://security-tracker.debian.org/tracker/CVE-2026-15059) | Medium 5.5 | `libsystemd0 257.13-1~deb13u1`, `libudev1 257.13-1~deb13u1` | Unlisted | Other packages |
| [CVE-2026-50812](https://security-tracker.debian.org/tracker/CVE-2026-50812) | Medium 5.5 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-5704](https://security-tracker.debian.org/tracker/CVE-2026-5704) | Medium 5.5 | `tar 1.35+dfsg-3.1` | Unlisted | Other packages |
| [CVE-2026-91094](https://security-tracker.debian.org/tracker/CVE-2026-91094) | Medium 5.5 | `dpkg 1.22.22` | Unlisted | Other packages |
| [CVE-2019-1010024](https://security-tracker.debian.org/tracker/CVE-2019-1010024) | Medium 5.3 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2019-1010025](https://security-tracker.debian.org/tracker/CVE-2019-1010025) | Medium 5.3 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2023-31437](https://security-tracker.debian.org/tracker/CVE-2023-31437) | Medium 5.3 | `libsystemd0 257.13-1~deb13u1`, `libudev1 257.13-1~deb13u1` | Unlisted | Other packages |
| [CVE-2023-31438](https://security-tracker.debian.org/tracker/CVE-2023-31438) | Medium 5.3 | `libsystemd0 257.13-1~deb13u1`, `libudev1 257.13-1~deb13u1` | Unlisted | Other packages |
| [CVE-2023-31439](https://security-tracker.debian.org/tracker/CVE-2023-31439) | Medium 5.3 | `libsystemd0 257.13-1~deb13u1`, `libudev1 257.13-1~deb13u1` | Unlisted | Other packages |
| [CVE-2026-3184](https://security-tracker.debian.org/tracker/CVE-2026-3184) | Medium 5.3 | `bsdutils 1:2.41.5-0+deb13u1`, `libblkid1 2.41.5-0+deb13u1`, `liblastlog2-2 2.41.5-0+deb13u1`, `libmount1 2.41.5-0+deb13u1`, `libsmartcols1 2.41.5-0+deb13u1`, `libuuid1 2.41.5-0+deb13u1`, `login 1:4.16.0-2+really2.41.5-0+deb13u1`, `mount 2.41.5-0+deb13u1`, `util-linux 2.41.5-0+deb13u1` | Unlisted | Other packages |
| [CVE-2026-95690](https://security-tracker.debian.org/tracker/CVE-2026-95690) | Medium 5.3 | `libssl3t64 3.5.10-1~deb13u1`, `openssl 3.5.10-1~deb13u1`, `openssl-provider-legacy 3.5.10-1~deb13u1` | Unlisted | Other packages |
| [CVE-2013-4392](https://security-tracker.debian.org/tracker/CVE-2013-4392) | Medium 5.0 | `libsystemd0 257.13-1~deb13u1`, `libudev1 257.13-1~deb13u1` | Unlisted | Other packages |
| [CVE-2025-6141](https://security-tracker.debian.org/tracker/CVE-2025-6141) | Medium 4.8 | `libncursesw6 6.5+20250216-2`, `libtinfo6 6.5+20250216-2`, `ncurses-base 6.5+20250216-2`, `ncurses-bin 6.5+20250216-2` | Unlisted | Other packages |
| [CVE-2026-115819](https://security-tracker.debian.org/tracker/CVE-2026-115819) | Medium 4.8 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2026-42250](https://security-tracker.debian.org/tracker/CVE-2026-42250) | Medium 4.8 | `libbz2-1.0 1.0.8-6` | Unlisted | Other packages |
| [CVE-2017-18018](https://security-tracker.debian.org/tracker/CVE-2017-18018) | Medium 4.7 | `coreutils 9.7-3` | Unlisted | Other packages |
| [CVE-2025-5278](https://security-tracker.debian.org/tracker/CVE-2025-5278) | Medium 4.4 | `coreutils 9.7-3` | Unlisted | Other packages |
| [CVE-2026-18477](https://security-tracker.debian.org/tracker/CVE-2026-18477) | Medium 4.4 | `tar 1.35+dfsg-3.1` | Unlisted | Other packages |
| [CVE-2026-18508](https://security-tracker.debian.org/tracker/CVE-2026-18508) | Medium 4.4 | `tar 1.35+dfsg-3.1` | Unlisted | Other packages |
| [CVE-2021-45346](https://security-tracker.debian.org/tracker/CVE-2021-45346) | Medium 4.3 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-125709](https://security-tracker.debian.org/tracker/CVE-2026-125709) | Medium 4.2 | `gcc-14-base 14.2.0-19`, `libgcc-s1 14.2.0-19`, `libstdc++6 14.2.0-19` | Unlisted | Other packages |
| [CVE-2026-102474](https://security-tracker.debian.org/tracker/CVE-2026-102474) | Medium 4.0 | `dash 0.5.12-12` | Unlisted | Other packages |
| [CVE-2011-3374](https://security-tracker.debian.org/tracker/CVE-2011-3374) | Low 3.7 | `apt 3.0.4`, `libapt-pkg7.0 3.0.4` | Unlisted | Other packages |
| [CVE-2026-100290](https://security-tracker.debian.org/tracker/CVE-2026-100290) | Low 3.7 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2026-115456](https://security-tracker.debian.org/tracker/CVE-2026-115456) | Low 3.7 | `gcc-14-base 14.2.0-19`, `libgcc-s1 14.2.0-19`, `libstdc++6 14.2.0-19` | Unlisted | Other packages |
| [CVE-2026-126765](https://security-tracker.debian.org/tracker/CVE-2026-126765) | Low 3.7 | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2024-56433](https://security-tracker.debian.org/tracker/CVE-2024-56433) | Low 3.6 | `login.defs 1:4.17.4-2+deb13u1`, `passwd 1:4.17.4-2+deb13u1` | Unlisted | Other packages |
| [CVE-2011-4116](https://security-tracker.debian.org/tracker/CVE-2011-4116) | Low 3.3 | `perl-base 5.40.1-6+deb13u1` | Unlisted | Other packages |
| [CVE-2026-119377](https://security-tracker.debian.org/tracker/CVE-2026-119377) | Low 3.3 | `libsqlite3-0 3.46.1-7+deb13u2` | Unlisted | SQLite |
| [CVE-2026-53910](https://security-tracker.debian.org/tracker/CVE-2026-53910) | Low 2.1 | `diffutils 1:3.10-4` | Unlisted | Other packages |
| [CVE-2005-2541](https://security-tracker.debian.org/tracker/CVE-2005-2541) | Unscored | `tar 1.35+dfsg-3.1` | Unlisted | Other packages |
| [CVE-2007-5686](https://security-tracker.debian.org/tracker/CVE-2007-5686) | Unscored | `login.defs 1:4.17.4-2+deb13u1`, `passwd 1:4.17.4-2+deb13u1` | Unlisted | Other packages |
| [CVE-2010-4756](https://security-tracker.debian.org/tracker/CVE-2010-4756) | Unscored | `libc-bin 2.41-12+deb13u5`, `libc6 2.41-12+deb13u5` | Unlisted | C library |
| [CVE-2026-40558](https://security-tracker.debian.org/tracker/CVE-2026-40558) | Unscored | `perl-base 5.40.1-6+deb13u1` | Unlisted | Other packages |
