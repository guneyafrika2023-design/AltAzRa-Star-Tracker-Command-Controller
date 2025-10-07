#!/usr/bin/env python
# coding=utf-8
import globals
from globals import DEBUG
import glob
from skyfield.api import N,S,E,W, wgs84, Star, load, Angle
from serial.tools.list_ports import comports
import datetime
from messiers import MessierObject
from Stars import StarsByCommonName, StarsByDesignation
from astrotelescope import AltAzCoordPair, ScopeClass, ObservationLocation, AstroException
import cmd2
import json
import cv2
import pyautogui
import imutils
import math
from skyfield import almanac
from datetime import timedelta, datetime
import os
from os.path import exists, getmtime, getctime
import subprocess
from RPiCam import RPiCam

class RAController(cmd2.Cmd):
    """RA Controller prototype"""

    def __init__(self, MessierCatalog, StarsByCommonName, StarsByDesignation, hist_file):
        """Initialize the base class as well as this one"""
        shortcuts = dict(cmd2.DEFAULT_SHORTCUTS)
        super().__init__(shortcuts=shortcuts, persistent_history_file=hist_file, persistent_history_length=500, allow_cli_args=False)

        self.default_to_shell = True

        self.temperature_C = 10.0
        self.pressure_mbar = 1013.0

        self.planets = load('de421.bsp')

        self.parameters = {}
        if exists(globals.parameterfilename):
            with open( globals.parameterfilename, 'r') as fp:
                self.parameters = json.load(fp)

        #Observation points:
        self.ObservationLocations = {
            "Istanbul": ObservationLocation(name="Istanbul", planet=self.planets["earth"], lat_deg=41.033055 * N, lon_deg=29.0 * E, elev_m=0.0),
            "Masukiye": ObservationLocation(name="Masukiye", planet=self.planets["earth"], lat_deg=40.6944 * N, lon_deg=30.1192 * E, elev_m=200.0),
            "Lima": ObservationLocation(name="Lima", planet=self.planets["earth"], lat_deg=12.046 * S, lon_deg=77.0427 * W, elev_m=0.0),
        }

        self.prompt = 'star-tracker> '
        # self.AltMicroStepMode = 8
        # self.AzMicroStepMode = 4

        self.telescope = ScopeClass( self.ObservationLocations["Istanbul"])

        #Messier Objects Catalog:
        self.MessierObject = MessierCatalog
        self.StarsByCommonName = StarsByCommonName
        self.StarsByDesignation = StarsByDesignation

        self.ser = None
        self.p = None

        self._Camera = RPiCam()
        self._Camera.Settings(shutter="4", aperture="2.8", iso="6400")


    connect_parser = cmd2.Cmd2ArgumentParser()
    group = connect_parser.add_mutually_exclusive_group()
    group.add_argument('-p', '--port', help='Serial port to connect')
    group.add_argument('-l', '--list', action="store_true", help='List serial ports')

    @cmd2.with_argparser(connect_parser)
    def do_connect(self, args):
        if DEBUG:
            print("DEBUG is ON!")
            self.telescope.Connect(None)
            return
        if args.list:
            ports = comports()
            for port, desc, hwid in sorted(ports):
                self.poutput("{}: {} [{}]".format(port, desc, hwid))
            self.poutput("")
            return
        elif len(comports()) == 0:
            self.poutput("No ports to connect to!")
            self.poutput("")
            return
        else:
            if args.port is None:
                ports = comports()
                if len(ports) == 1:
                    self.p = ports[0].device
                else:
                    self.poutput("Specify port:")
                    for port, desc, hwid in sorted(ports):
                        self.poutput("{}: {} [{}]".format(port, desc, hwid))
                    return
            else:
                self.p = args.port

            try:
                self.telescope.Connect(self.p)
            except AstroException.ConnectionFault as e:
                print("Connection to {} failed!\n".format(self.p))
                return
            else:
                self.poutput("Connected to {}\n".format(self.p))


    def do_disconnect(self, _):
        if self.telescope.isConnected:
            self.telescope.Disconnect()
            self.poutput("Disconnected from telescope\n")
        else:
            self.poutput("Not connected anyway!\n")

    loc_parser = cmd2.Cmd2ArgumentParser()
    loc_group = loc_parser.add_mutually_exclusive_group()
    loc_group.add_argument('-n', '--name', help='Specify observation location by name')
    loc_group.add_argument('-l', '--list', action='store_true', help='List available observation locations in database')

    @cmd2.with_argparser(loc_parser)
    def do_location(self, args):
        """Specify observation location"""
        if args.name:
            try:
                self.telescope.setLocation( self.ObservationLocations[ args.name ] )
            except KeyError:
                self.poutput("Location name not found in database")

        if args.list:
            self.poutput(60 * '-')
            for x in self.ObservationLocations.values():
                self.poutput( str(x) )
            self.poutput( 60*'-' )
            self.poutput( '' )

        self.poutput("Current observation location is {}".format( str(self.telescope.Location) ))
        self.poutput("")

    def do_status(self, args):
        self.poutput("Observation Location: {0}".format(str(self.telescope.Location)))
        self.poutput("UTC Now: {0}".format(datetime.utcnow()))
        if not DEBUG:
            if self.telescope.isConnected:
                self.poutput("Connected to telescope")
            else:
                self.poutput("Not connected")
        else:
            self.poutput("DEBUGGING!")

        self.poutput("Polar alignment status: " + "Aligned" if self.telescope.isNorthAligned else "Not aligned")
        self.poutput("")

        if self.telescope.isNorthAligned:
            self.telescope.printTrackingStatus()
            if self.telescope.isTracking:
                self.poutput("Telescope points to (Ra-Dec): {0.ra._degrees:.4f}, {0.dec.degrees:.4f}".format(self.telescope.EqPosition))
                self.poutput("Telescope points to (Alt-Az): {0[0].degrees:.4f}, {0[1].degrees:.4f}".format(self.telescope.altaz_natural()))
            else:
                self.telescope.updateEqPositionbyHorizontal()
                self.poutput("Telescope points to (Ra-Dec): {0.ra._degrees:.4f}, {0.dec.degrees:.4f}".format(self.telescope.EqPosition))
                self.poutput("Telescope points to (Alt-Az): {0.Alt.degrees:.4f}, {0.Az.degrees:.4f}".format(self.telescope.HorizontalPosition_natural))

            self.poutput("")


    jog_parser = cmd2.Cmd2ArgumentParser()
    jog_parser.add_argument('-a', '--alt', type=float, default=0.0, help='Altitude displacement')
    jog_parser.add_argument('-z', '--az', type=float, default=0.0, help='Azimuth displacement')

    @cmd2.with_argparser(jog_parser)
    def do_jog(self, args):
        """Enter jog commands"""
        assert -180.0 < args.alt < 180.0
        assert -360.0 < args.az < 360.0

        self.telescope.jog( args.alt, args.az )
        self.poutput("")

    move_parser = cmd2.Cmd2ArgumentParser()
    move_parser.add_argument('-a', '--alt', type=float, default=0.0, help='Altitude displacement')
    move_parser.add_argument('-z', '--az', type=float, default=0.0, help='Azimuth displacement')

    @cmd2.with_argparser(move_parser)
    def do_move(self, args):
        """Enter move commands"""
        assert -180.0 < args.alt < 180.0
        assert -360.0 < args.az < 360.0
        self.poutput("WARNING: This implementation assumes initial position of the RA axis")
        self.poutput("Otherwise, the move command will degenerate the north alignment")
        try:
            self.telescope.move( args.alt, args.az )
        except (AstroException.NotAligned, AstroException.NotConnected, AstroException.LocationNotSet) as e:
            self.poutput(e.message+'\n')
            return

    def do_confirm_alignment(self, _):
        """Confirm that the telescope axis is now pointing to the North Pole"""

        try:
            self.telescope.northAlign()
        except (AstroException.NeedsRewind, AstroException.NotConnected, AstroException.LocationNotSet) as e:
            self.poutput(e.message+'\n')
            return

        self.poutput("Alignment confirmed. Assuming telescope points to North Pole")
        t = self.telescope.altaz_natural()
        self.poutput("Alt, Az: {0:.4f}, {1:.4f}".format( t[0].degrees, t[1].degrees ))
        self.poutput("")

    goto_parser = cmd2.Cmd2ArgumentParser()
    goto_group = goto_parser.add_mutually_exclusive_group()
    goto_group.add_argument('-s', '--star', help='Star name')
    goto_group.add_argument('-m', '--messier', help='Messier object name')
    goto_group.add_argument('-p', '--planet', help='Planet name (e.g. "venus") or "sun"')
    goto_group.add_argument('-z', '--altaz', help='Alt-Az coordinates, as a tuple containing two coordinates in degrees')
    goto_group.add_argument('-r', '--radec', help='Ra-Dec coordinates, as a tuple containing two coordinates in degrees')
    #goto_group.add_argument('-c', '--cardinal', help='Cardinal point name (zenith, home, ...)')

    @cmd2.with_argparser(goto_parser)
    def do_goto(self, args):
        """Perform goto to predefined objects or RA/DEC coordinates"""
        if args.star or args.planet or args.messier or args.altaz or args.radec:
            if args.altaz:
                t=eval(args.altaz)
                assert(isinstance(t, tuple)) and len(t) == 2 and 0.0<=t[0]<=90.0 and 0.0<=t[1]<360.0

                self.telescope.GoToAltAz(AltAzCoordPair(Angle(degrees=t[0]), Angle(degrees=t[1])))
                self.poutput("")
                return

            elif args.radec:
                t=eval(args.radec)
                assert(isinstance(t, tuple)) and len(t) == 2 and 0.0<=t[0]<=360.0 and -90.0<=t[1]<90.0

                self.telescope.GoToRaDec(t)
                self.poutput("")
                return

            elif args.star:
                try:
                    Target_object = self.StarsByCommonName[args.star.lower()]
                except KeyError:
                    try:
                        Target_object = self.StarsByDesignation[args.star.lower()]
                    except KeyError:
                        self.poutput("Star name not found in database!\n")

            elif args.planet:
                try:
                    Target_object = self.planets[args.planet]
                except KeyError:
                    self.poutput("Planet name not found in database!\n")
                    self.poutput("")

            elif args.messier:
                try:
                    Target_object = self.MessierObject[args.messier]
                except KeyError:
                    self.poutput("Messier name not found in database!\n")

        # elif args.cardinal:
        #     TargetPos = self.CardinalPoints[args.cardinal]
        else:
            self.poutput("No goto target specified!\n")
            return

        try:
            self.telescope.GoTo(Target_object)
        except (AstroException.NotConnected, AstroException.NotAligned, AstroException.LocationNotSet, AstroException.NeedsRewind) as e:
            self.poutput(e.message+"\n")


    tracking_parser = cmd2.Cmd2ArgumentParser()
    tracking_group = tracking_parser.add_mutually_exclusive_group()
    tracking_group.add_argument('-s', '--start', action="store_true", help='Start tracking')
    tracking_group.add_argument('-p', '--stop', action="store_true", help='Stop tracking and automatically rewind')

    @cmd2.with_argparser(tracking_parser)
    def do_tracking(self, args):
        """Enter tracking start/stop commands"""
        if args.start:
            self.telescope.trackingStart()
        elif args.stop:
            self.telescope.trackingStopRewind()

    parameter_parser = cmd2.Cmd2ArgumentParser()
    parameter_listgroup = parameter_parser.add_mutually_exclusive_group()
    parameter_pgroup = parameter_listgroup.add_argument_group()
    parameter_listgroup.add_argument('-l', '--list', action="store_true", help='List effective parameter values')
    parameter_pgroup.add_argument('--camera_folder', help='Path to folder where images taken by the camera are stored')
    parameter_pgroup.add_argument('--coeff2', help='Sample parameter 2')
    parameter_pgroup.add_argument('--coeff3', help='Sample parameter 2')
    parameter_pgroup.add_argument('--save', action="store_true", help='Save parameters to file')
    parameter_pgroup.add_argument('--delete', help='Delete listed parameters')

    @cmd2.with_argparser(parameter_parser)
    def do_parameter(self, args):
        """Display or change effective application parameters"""
        if args.list:
            for p in self.parameters:
                print( str(p) +":\t"+ str(self.parameters[p]) )
        if args.camera_folder:
            self.parameters['camera_folder'] = str(args.camera_folder)
        if args.save:
            with open( globals.parameterfilename, 'w+') as fp:
                json.dump(self.parameters, fp)
                print("Parameters saved in file.\n")
        if args.delete:
            for x in str(args.delete).split(' '):
                del self.parameters[x]

    def do_centerpolaris(self, args):
        """Use graphical aid to center polaris in the view"""
        self.CenterPolarisAid()

    def do_northalignment(self, args):
        """Use the visual North Alignment procedure."""
        self.NorthAlignmentAid(ts=self.telescope.ts, location=self.telescope.Location)

    def do_platesolve(self, args):
        """Capture an image and solve for the coordinates, if successful sync the telescope to solved coordinates."""
        self._Camera.Settings(shutter="4", aperture="2.8", iso="6400")
        self._Camera.Connect()
        InputFileName, ImgDate = self._Camera.CaptureAndDownload()
        self._Camera.Disconnect()
        OutputFileName = InputFileName+".platesolved.txt"

        print(f"Image date: {ImgDate} UTC")

        if not os.path.exists(globals.PlateSolver):
            raise FileNotFoundError(f"Plate solver software does not exist at path {globals.PlateSolver}!")
        print("Solving...")
        subprocess.call(
            f'{globals.PlateSolver} {globals.PlateSolverOptions} {InputFileName} {OutputFileName}')

        with open(OutputFileName, "r") as fp:
            result = fp.readline()
            if result.startswith("OK"):
                PlateSolveRa, PlateSolveDec = (Angle(degrees=float(fp.readline())), Angle(degrees=float(fp.readline())))
                print(f"\nPlate solved (Ra, Dec): {PlateSolveRa.degrees:.2f}, {PlateSolveDec.degrees:.2f}")

                self.telescope.updateEqPositionbyHorizontal()
                print(f"The telescope thinks that it is looking at (Ra, Dec): {self.telescope.EqPosition.ra._degrees:.2f}, {self.telescope.EqPosition.dec.degrees:.2f}\n")

                PlateSolution = self.telescope.Location.natural().at(self.telescope.ts.now()).observe(Star(ra=PlateSolveRa, dec=PlateSolveDec))
                Separation = self.telescope.Location.natural().at(self.telescope.ts.now()).observe(self.telescope.EqPosition).separation_from(PlateSolution)
                print(f"Separation: {Separation.degrees} degrees")

                print(f"Syncing telescope to plate solution")
                self.telescope.SynctoRaDec(ra=PlateSolveRa, dec=PlateSolveDec, dt=ImgDate)
                print("")
            else:
                print(result)

    capture_series_parser = cmd2.Cmd2ArgumentParser()
    capture_series_parser.add_argument('-n', '--nframes', type=int, default=1, help='Number of frames')
    capture_series_parser.add_argument('-l', '--alias', default="", help='What you are shooting')
    capture_series_parser.add_argument('-s', '--seconds', type=int, default=1, help='Seconds of exposure')
    capture_series_parser.add_argument('-a', '--aperture', type=float, default=4, help='Aperture setting')
    capture_series_parser.add_argument('-i', '--iso', type=int, default=1600, help='ISO')

    @cmd2.with_argparser(capture_series_parser)
    def do_capture_series(self, arg):
        """Capture specified number of exposures to be stacked. Press Esc to interrupt series."""
        if not self.telescope.isTracking:
            raise AstroException.NotTracking
        self._Camera.Settings(shutter=str(arg.seconds), aperture=str(arg.aperture), iso=str(arg.iso))
        self._Camera.Connect()
        self._Camera.SeriesCaptureAndDownload(howmany=arg.nframes, alias=arg.alias)
        print("")


    def do_quit(self, arg):
        """Quit the application gracefully."""
        return True

    # def LatestPicture(self):
    #     if self.parameters['camera_folder']:
    #         folder = self.parameters['camera_folder']
    #     else:
    #         folder = globals.camera_folder_default
    #
    #     list_of_files = glob.glob(folder+"\\*.jpg")
    #     assert list_of_files
    #     latest_file = max(list_of_files, key=os.path.getctime)
    #     print(latest_file)
    #     dt = datetime.fromtimestamp(getmtime(latest_file))
    #     delta = datetime.now() - dt
    #     if delta > timedelta(minutes=1):
    #         print(f"WARNING: The file is old: {delta.days} days and {delta.seconds} seconds")
    #     ImageDate = datetime.fromtimestamp(getmtime(latest_file))
    #     ImageDate_utc = ImageDate - timedelta(hours=3)
    #     return latest_file,  ImageDate_utc
    #

    def NorthAlignmentAid(self, ts, location):
        def PolarisAngle(dt=None):
            # now=datetime.utcnow()
            if dt:
                now = dt  # dt is given as timezone-unaware, and in UTC
            else:
                now = datetime.now() - timedelta(hours=3)
                # now=datetime.strptime('2022-08-15 03:30:06', '%Y-%m-%d %H:%M:%S')

            yesterday = now - timedelta(hours=24)
            siderealday = timedelta(hours=23, minutes=56, seconds=4.09)

            #here = Topos('41.033 N', '29.0 E')
            here = wgs84.latlon( self.telescope.Location.latitude_degrees, self.telescope.Location.longitude_degrees )

            ts = load.timescale()
            t0 = ts.utc(yesterday.year, yesterday.month, yesterday.day, yesterday.hour, yesterday.minute,
                        yesterday.second)
            t1 = ts.utc(now.year, now.month, now.day, now.hour, now.minute, now.second)

            polaris = Star(ra=Angle(degrees=37.94614689), dec_degrees=89.26413805)

            eph = load('de421.bsp')
            f = almanac.meridian_transits(eph, polaris, here)
            t, y = almanac.find_discrete(t0, t1, f)

            transits = [almanac.MERIDIAN_TRANSITS[yi] for yi in y]

            if transits[-1] == 'Meridian transit':
                LastMeridianTransit = datetime.strptime(t.utc_strftime('%Y-%m-%d %H:%M:%S')[-1], '%Y-%m-%d %H:%M:%S')
            else:
                LastMeridianTransit = datetime.strptime(t.utc_strftime('%Y-%m-%d %H:%M:%S')[-2], '%Y-%m-%d %H:%M:%S')
            return ((now - LastMeridianTransit) / siderealday) * 360

        def image_click_event(event, x, y, flags, params):
            global ImgCenterX, ImgCenterY, ZoomFactor

            if event == cv2.EVENT_LBUTTONDOWN:
                print(x - ImgCenterX, -(y - ImgCenterY))
                rx, ry = RotatePoint(ImgCenterX, ImgCenterY, x, y, self.telescope.Location.Alpha0_deg) #not Alpha0_adjusted!
                print(f"Knob Rotations (Alt, Az): "
                      f"{-(ry - ImgCenterY) / (AltAlignmentScrewPixelsPerRotation * ZoomFactor):.2f}, "
                      f"{(rx - ImgCenterX) / (AzAlignmentScrewPixelsPerRotation * ZoomFactor):.2f}")

        def RotatePoint(cx, cy, px, py, rotationangle):
            A = int(math.sqrt((px - cx) ** 2 + (py - cy) ** 2))
            dy = py - cy
            dx = px - cx
            if dx == 0:
                if dy <= 0:
                    theta = 90.0
                else:
                    theta = 270.0
            else:
                theta = math.degrees(math.atan(-dy / dx))
            if (dx < 0):
                theta = 180 + theta

            return (int(cx + A * math.cos(math.radians(theta + rotationangle))),
                    int(cy - A * math.sin(math.radians(theta + rotationangle))))

        def PlotStar(overlay, ra, dec, alpha0, dt, PixPerDeg, ScaleFactor, cx, cy, RAofPolaris,
                     SphericalCorrection):
            theta = +RAofPolaris - ra._degrees + 90.0 + PolarisAngle(dt) + alpha0
            if theta > 360.0:
                theta -= 360.0
            if theta < 0:
                theta += 360.0

            A = (90 - dec.degrees) * PixPerDeg * ScaleFactor * SphericalCorrection
            xrot, yrot = int(cx + A * math.cos(math.radians(theta))), int(cy - A * math.sin(math.radians(theta)))

            cv2.circle(overlay, (xrot, yrot), int(ScreenHeight * 0.013), (0, 0, 255),
                       thickness=int(ScreenHeight * 0.006), lineType=8, shift=0)
            cv2.putText(overlay, str(c), (xrot + int(ScreenHeight * 0.020), yrot + 5), cv2.FONT_HERSHEY_SIMPLEX,
                        fontScale=ScreenHeight * 0.9 / 2160,
                        color=(200, 200, 255), thickness=int(ScreenHeight * 0.0015))

        Alpha0_adjustment=-13.5
        ScreenWidth, ScreenHeight = pyautogui.size()

        PixelsPerDegree = 533.74  # Specific to Sigma lens @ 200mm when screen height is 2160
        AltAlignmentScrewPixelsPerRotation = int(globals.AltAlignmentScrewDegreesPerRotation * PixelsPerDegree * ScreenHeight/2160)
        AzAlignmentScrewPixelsPerRotation = int(globals.AzAlignmentScrewDegreesPerRotation * PixelsPerDegree * ScreenWidth/3840)

        northalignment_stars_ICRS = {
            # ICRS:.
            'Polaris': (Star(ra=Angle(degrees=38.08732), dec_degrees=89.2593), 0.965),
            'HIP 3128': (Star(ra=Angle(degrees=10.31036), dec_degrees=89.4406),0.965),
            'HIP 17195': (Star(ra=Angle(degrees=55.20239), dec_degrees=89.0996),0.965),
            'HIP 7283': (Star(ra=Angle(degrees=23.64886), dec_degrees=89.0110),0.965),
            'Lambda Umi': (Star(ra=Angle(degrees=259.35533), dec_degrees=89.0425),0.965),
            'Yildun': (Star(ra=Angle(degrees=263.09571), dec_degrees=86.5916),0.973),
            'HIP 47953': (Star(ra=Angle(degrees=145.88768), dec_degrees=89.5696),0.965),
            'HIP 101884': (Star(ra=Angle(degrees=310.19253), dec_degrees=89.4079),0.965),
            'HIP 5372': (Star(ra=Angle(degrees=17.24070), dec_degrees=86.2535),0.972),
            'HIP 37391': (Star(ra=Angle(degrees=115.03221), dec_degrees=87.0175),0.973),
            't1': (Star(ra=Angle(degrees=320.52314), dec_degrees=89.7746),0.965),
        }

        self._Camera.Settings(shutter="4", aperture="2.8", iso="6400")
        self._Camera.Connect()
        jpgfile, ImageDate_utc = self._Camera.CaptureAndDownload()
        self._Camera.Disconnect()
        image = cv2.imread(jpgfile, cv2.IMREAD_COLOR)

        WindowScale = 1.0
        EOS6DHeight, EOS6DWidth = (3648, 5472)

        global ZoomFactor
        ZoomFactor = 1

        northalignment_stars_Jnow = {}
        for star in northalignment_stars_ICRS:
            time = ts.utc(ImageDate_utc.year, ImageDate_utc.month, ImageDate_utc.day, ImageDate_utc.hour, ImageDate_utc.minute,
                          ImageDate_utc.second)
            ra1, dec1, *_ = location.natural().at(time).observe(northalignment_stars_ICRS[star][0]).apparent().radec(epoch=ts.now())
            northalignment_stars_Jnow[star] = (Star(ra1, dec1), northalignment_stars_ICRS[star][1])

        Alpha_increment = 2.0

        print("Polaris Angle: "+str(PolarisAngle(datetime.now())))

        while True:
            # Downsize and maintain aspect ratio
            if ZoomFactor == 1:
                AOI_width, AOI_height = (EOS6DWidth, EOS6DHeight)
                UlcX, UlcY = (0, 0)
                image_cropped = image
                image_resized = imutils.resize(image_cropped, height=int(ScreenHeight * WindowScale))
            elif ZoomFactor == 4:
                AOI_width, AOI_height = (int(EOS6DWidth / ZoomFactor), int(EOS6DHeight / ZoomFactor))
                UlcX, UlcY = (int(EOS6DWidth * ((1 - 1 / ZoomFactor) / 2)), int(EOS6DHeight * ((1 - 1 / ZoomFactor) / 2)))
                image_cropped = image[UlcY:UlcY + AOI_height, UlcX:UlcX + AOI_width]
                image_resized = imutils.resize(image_cropped, height=int(ScreenHeight * WindowScale))

            ScaleFactor = ScreenHeight * WindowScale / AOI_height
            ImgSizeVertical, ImgSizeHorizontal, *_ = image_resized.shape

            global ImgCenterX, ImgCenterY
            ImgCenterX, ImgCenterY = (int(ImgSizeHorizontal / 2), int(ImgSizeVertical / 2))

            overlay = image_resized.copy()

            Alpha0_adjusted = location.Alpha0_deg + Alpha0_adjustment
            print(f"Alpha0_adjusted: {Alpha0_adjusted:.2f}")

            for c in (0.025, 0.010):
                cv2.circle(overlay, (int(ImgSizeHorizontal / 2), int(ImgSizeVertical / 2)), int(ScreenHeight*c), (0, 0, 255), thickness=4,
                           lineType=8, shift=0)

            transparency = 0.45

            for c in northalignment_stars_Jnow:
                PlotStar(overlay, northalignment_stars_Jnow[c][0].ra, northalignment_stars_Jnow[c][0].dec, Alpha0_adjusted, ImageDate_utc,
                         PixelsPerDegree, ScaleFactor, ImgCenterX, ImgCenterY, northalignment_stars_Jnow['Polaris'][0].ra._degrees, northalignment_stars_Jnow[c][1])

            result = cv2.addWeighted(overlay, transparency, image_resized, 1 - transparency, 0)
            cv2.imshow('Polar Alignment', result)

            cv2.setMouseCallback('Polar Alignment', image_click_event)

            key = cv2.waitKeyEx(0)
            #print(key)
            if key == 13:  # Enter key
                if ZoomFactor == 1:
                    ZoomFactor = 4
                else:
                    ZoomFactor = 1
            elif key == 2424832:
                Alpha0_adjustment += Alpha_increment
            elif key == 2555904:
                Alpha0_adjustment -= Alpha_increment
            elif key in range(49,58):
                Alpha_increment = 0.25 * (int(key)-48)
            elif key == 48:
                Alpha_increment = 5
            elif key == 42:
                Alpha_increment = 10
            elif key == 8:
                Alpha0_adjustment = 0
            elif key == 27:
                break

        cv2.destroyAllWindows()

    def CenterPolarisAid(self):
        def image_click_event(event, x, y, flags, params):
            global ImgCenterX, ImgCenterY, ZoomFactor

            if event == cv2.EVENT_LBUTTONDOWN:
                dx, dy = (x - ImgCenterX, -(y - ImgCenterY)) #Camera is aligned with Alt/Az axes, no rotation of axes needed here
                print(f"dx, dy: {(dx, dy)}")
                self.telescope.jog(altincr_deg=dy/(globals.PixelsPerDegreeY*ZoomFactor), azincr_deg=dx/(globals.PixelsPerDegreeX*ZoomFactor))
                self.poutput("")


        def RotatePoint(cx, cy, px, py, rotationangle):
            A = int(math.sqrt((px - cx) ** 2 + (py - cy) ** 2))
            dy = py - cy
            dx = px - cx
            if dx == 0:
                if dy <= 0:
                    theta = 90.0
                else:
                    theta = 270.0
            else:
                theta = math.degrees(math.atan(-dy / dx))
            if (dx < 0):
                theta = 180 + theta

            return (int(cx + A * math.cos(math.radians(theta + rotationangle))),
                    int(cy - A * math.sin(math.radians(theta + rotationangle))))

        ScreenWidth, ScreenHeight = pyautogui.size()

        PixelsPerDegree = 533.74  # Specific to Sigma lens @ 200mm when screen height is 2160
        AltAlignmentScrewPixelsPerRotation = int(globals.AltAlignmentScrewDegreesPerRotation * PixelsPerDegree * ScreenHeight/2160)
        AzAlignmentScrewPixelsPerRotation = int(globals.AzAlignmentScrewDegreesPerRotation * PixelsPerDegree * ScreenWidth/3840)

        self._Camera.Settings(shutter="4", aperture="2.8", iso="6400")
        self._Camera.Connect()
        jpgfile, ImageDate_utc = self._Camera.CaptureAndDownload()
        self._Camera.Disconnect()
        image = cv2.imread(jpgfile, cv2.IMREAD_COLOR)

        WindowScale = 1.0
        EOS6DHeight, EOS6DWidth = (3648, 5472)

        global ZoomFactor
        ZoomFactor = 1

        while True:
            # Downsize and maintain aspect ratio
            if ZoomFactor == 1:
                AOI_width, AOI_height = (EOS6DWidth, EOS6DHeight)
                UlcX, UlcY = (0, 0)
                image_cropped = image
                image_resized = imutils.resize(image_cropped, height=int(ScreenHeight * WindowScale))
            elif ZoomFactor == 4:
                AOI_width, AOI_height = (int(EOS6DWidth / ZoomFactor), int(EOS6DHeight / ZoomFactor))
                UlcX, UlcY = (int(EOS6DWidth * ((1 - 1 / ZoomFactor) / 2)), int(EOS6DHeight * ((1 - 1 / ZoomFactor) / 2)))
                image_cropped = image[UlcY:UlcY + AOI_height, UlcX:UlcX + AOI_width]
                image_resized = imutils.resize(image_cropped, height=int(ScreenHeight * WindowScale))

            ScaleFactor = ScreenHeight * WindowScale / AOI_height
            ImgSizeVertical, ImgSizeHorizontal, *_ = image_resized.shape

            global ImgCenterX, ImgCenterY
            ImgCenterX, ImgCenterY = (int(ImgSizeHorizontal / 2), int(ImgSizeVertical / 2))

            overlay = image_resized.copy()

            for c in (0.025, 0.010):
                cv2.circle(overlay, (int(ImgSizeHorizontal / 2), int(ImgSizeVertical / 2)), int(ScreenHeight*c), (0, 0, 255), thickness=4,
                           lineType=8, shift=0)

            transparency = 0.45

            result = cv2.addWeighted(overlay, transparency, image_resized, 1 - transparency, 0)
            cv2.imshow('Center Polaris', result)

            cv2.setMouseCallback('Center Polaris', image_click_event)

            key = cv2.waitKeyEx(0)
            #print(key)
            if key == 13:  # Enter key
                if ZoomFactor == 1:
                    ZoomFactor = 4
                else:
                    ZoomFactor = 1
            elif key == 27:
                break

        cv2.destroyAllWindows()


if __name__ == '__main__':
    import sys

    history_file = '~/.persistent_history.cmd2'

    # Create an instance of the Pirate derived class and enter the REPL with cmdloop().
    RAC = RAController( MessierObject, StarsByCommonName, StarsByDesignation, hist_file=history_file )
    sys_exit_code = RAC.cmdloop()
    print('Exiting with code: {!r}'.format(sys_exit_code))
    sys.exit(sys_exit_code)
