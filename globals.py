from pathlib import Path
from os.path import join

DEBUG = False

AltAxisBiggerPulleyTeeth = 73
AltAxisSmallerPulleyTeeth = 40
AzAxisBiggerPulleyTeeth = 270
AzAxisSmallerPulleyTeeth = 40

parameterfilename = "parameters.json"
camera_folder_default = join( str(Path.home()), "AstroPictures")
PlateSolver = "\\Program Files (x86)\\PlateSolver\\PlateSolver.exe"
PlateSolverOptions = "/solvefile"

PixelsPerDegreeX = int((5472/(615.13/60)))
PixelsPerDegreeY = int((3648/(410.09/60)))

AltAlignmentScrewDegreesPerRotation = (461.32 / PixelsPerDegreeX) / 3
AzAlignmentScrewDegreesPerRotation = (779 / PixelsPerDegreeY) / 10
