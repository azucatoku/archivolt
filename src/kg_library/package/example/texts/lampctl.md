# lampctl 1.2: setting a reading lamp from the command line

lampctl is a made-up tool that sets the level and the colour of a reading lamp. It is described here only so that there is something to look up.

## Setting the level

`lampctl level 500` sets the lamp so that there are 500 lux on the page at a height of 45 cm. The height is given with `--height`, in centimetres; without it the tool takes 45. Levels from 100 to 1000 are accepted, and any other value is refused with an error.

## Setting the colour

`lampctl colour 2700` sets the colour temperature in kelvin, from 2700 to 6500. Since version 1.2 the colour is kept when the level is changed. Before that, each change of the level put the colour back to 4000 K.

## Known problems

The tool does not measure anything: it works out the level from the height that it was given, so that a wrong height gives a wrong level.
