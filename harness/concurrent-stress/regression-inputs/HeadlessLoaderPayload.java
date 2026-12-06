// Copyright 2026 The AndroidARC Authors
// SPDX-License-Identifier: Apache-2.0
// Compile into a SEPARATE DEX, never put it on the main fixture's class path.
public final class HeadlessLoaderPayload {
    public static final Object TOKEN = new Object();
    public static int run() {
        return new Helper().value() + "resolved-dex-string".length();
    }
    private static final class Helper {
        int value() { return 23; }
    }
}
