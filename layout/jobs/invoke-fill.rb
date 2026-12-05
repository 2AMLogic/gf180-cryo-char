# KLayout's -rd values are strings. This deck passes its thread count directly
# into RBA::TilingProcessor, whose API requires an Integer.
$threads = 8
$Metal2_ignore_active = true
load $deck
