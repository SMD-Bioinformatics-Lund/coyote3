#!/bin/sh
set -eu

# Security fixes available after the pinned Alpine v3.24 image was published.
apk add --no-cache --upgrade 'busybox>=1.37.0-r32' 'busybox-binsh>=1.37.0-r32' \
    'ssl_client>=1.37.0-r32' 'libcrypto3>=3.5.10-r0' 'libssl3>=3.5.10-r0' 'libxml2>=2.13.9-r5' \
    'libexpat>=2.11.0-r0'
