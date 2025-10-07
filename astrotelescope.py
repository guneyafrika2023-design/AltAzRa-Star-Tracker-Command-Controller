import globals
from globals import DEBUG
from skyfield.api import N,S,E,W, wgs84, Star, load, Angle
from skyfield.vectorlib import VectorSum
from skyfield.jpllib import ChebyshevPosition
from skyfield.positionlib import Apparent
from serial import Serial
from math import pi, asin

class AstroException:
    class LocationNotSet(Exception):
        def __init__(self):
            self.message = "Observation location not set!"

    class NotAligned(Exception):
        def __init__(self):
            self.message = "Telescope not north-aligned!"

    class NotConnected(Exception):
        def __init__(self):
            self.message = "Telescope not connected!"

    class ConnectionFault(Exception):
        def __init__(self):
            self.message = "Connection fault!"

    class TargetInvisible(Exception):
        def __init__(self):
            self.message = "Target invisible!"

    class TargetNotAchievable(Exception):
        def __init__(self):
            self.message = "Moving the camera to this target may result in a physical collision!"

    class AlreadyConnected(Exception):
        def __init__(self):
            self.message = "Already connected to telescope!"

    class NoJogWhenAligned(Exception):
        def __init__(self):
            self.message = "Jog command is not allowed when telescope is in 'north aligned' status!"

    class AlreadyTracking(Exception):
        def __init__(self):
            self.message = "Telescope is already tracking!"

    class NotTracking(Exception):
        def __init__(self):
            self.message = "Telescope not tracking!"

    class NeedsRewind(Exception):
        def __init__(self):
            self.message = "Telescope tracking needs to be rewound before further operation!"


class AltAzCoordPair:
    def __init__( self, Alt=Angle(degrees=0.0), Az=Angle(degrees=0.0) ):
        assert( isinstance( Alt, Angle ) )
        assert( isinstance( Az, Angle ) )
        assert( -90.0 <= Alt.degrees <= 90.0 )
        assert( 0.0 <= Az.degrees < 360.0 )
        self.Alt = Alt
        self.Az = Az
        self.AltMicroStepMode = 8
        self.AzMicroStepMode = 4

    def __str__(self):
        return "ALT: {0}, AZ: {1}".format( self.Alt, self.Az )

    def AltMicroStepsPerDegree(self):
        return 200.0 * 100.0 * (globals.AltAxisBiggerPulleyTeeth / globals.AltAxisSmallerPulleyTeeth) * self.AltMicroStepMode / 360.0

    def AzMicroStepsPerDegree(self):
        return 200.0 * 100.0 * (globals.AzAxisBiggerPulleyTeeth / globals.AzAxisSmallerPulleyTeeth) * self.AzMicroStepMode / 360.0

    def azSector(self):
        if 0<= self.Az.degrees < 180.0:
            return 0
        else:
            return 1

    def gotoAngleDelta(self, x):
        assert( isinstance( x, AltAzCoordPair ) )
        #We are going from self to x:
        s = x.Alt.degrees - self.Alt.degrees

        if self.azSector() == x.azSector():
            return s, x.Az.degrees - self.Az.degrees
        elif self.azSector() == 0:
            r = -(self.Az.degrees + 360.0 - x.Az.degrees)
            if r >= 360.0:
                r -= 360.0
            return s, r
        else:
            r = 360.0 - self.Az.degrees + x.Az.degrees
            if r >= 360.0:
                r -= 360.0
            return s, r

    def gotoMicroSteps(self, x):
        assert( isinstance( x, AltAzCoordPair ) )
        return round(self.gotoAngleDelta(x)[0]*self.AltMicroStepsPerDegree()), round(self.gotoAngleDelta(x)[1]*self.AzMicroStepsPerDegree())

    def gotoCommand(self, x):
        assert( isinstance( x, AltAzCoordPair ) )
        return "<:{:+07d};{:+07d}#>".format( *self.gotoMicroSteps(x) )

class ScopeClass:
    def __init__(self, location):
        assert( isinstance( location, ObservationLocation ) )
        self.Location = location

        self.ts = load.timescale()

        self.EqPosition = None
        self.HorizontalPosition_natural = None
        self.HorizontalPosition_translated = None
        self.isNorthAligned = False
        self.isConnected = False
        self.isTracking = False
        self.trackingStartTime = None
        self.needsRewind = False
        self.ser = None

        self.AltMicroStepMode = 8
        self.AzMicroStepMode = 4
        self.AltMicroStepsPerDegree = 200.0 * 100.0 * (globals.AltAxisBiggerPulleyTeeth / globals.AltAxisSmallerPulleyTeeth) * self.AltMicroStepMode / 360.0
        self.AzMicroStepsPerDegree = 200.0 * 100.0 * (globals.AzAxisBiggerPulleyTeeth / globals.AzAxisSmallerPulleyTeeth) * self.AzMicroStepMode / 360.0

    def setEqPosition(self, s):
        assert (isinstance(s, Star) or isinstance(s, VectorSum) or isinstance(s, ChebyshevPosition) )
        self.EqPosition = s


    def setRaDec(self, ra, dec):
        assert( isinstance(ra, Angle) )
        assert( isinstance(dec, Angle) )
        self.EqPosition = Star( ra, dec, epoch=self.ts.now() )

    def altaz_natural(self):
        if self.Location is None:
            raise AstroException.LocationNotSet
        else:
            #return self.Location.natural().at(self.ts.now()).observe(self.EqPosition).apparent().altaz('standard')
            return self.Location.natural().at(self.ts.now()).observe(self.EqPosition).apparent().altaz()

    def altaz_translated_at(self, SecondsSinceTrackingStart):
        if self.Location is None:
            raise AstroException.LocationNotSet
        else:
            #return self.Location.translated_at(SecondsSinceTrackingStart).at(self.ts.now()).observe(self.EqPosition).apparent().altaz('standard')
            return self.Location.translated_at(SecondsSinceTrackingStart).at(self.ts.now()).observe(self.EqPosition).apparent().altaz()

    def altaz_translated(self):
        if self.Location is None:
            raise AstroException.LocationNotSet
        else:
            #return self.Location.translated().at(self.ts.now()).observe(self.EqPosition).apparent().altaz('standard')
            return self.Location.translated().at(self.ts.now()).observe(self.EqPosition).apparent().altaz()

    def RaDecbyAltAz(self, altaz):
        #alt_angle and az_angle are "natural" references, not "translated"
        if self.Location is None:
            raise AstroException.LocationNotSet
        elif not self.isNorthAligned:
            raise AstroException.NotAligned
        else:
            return self.Location.natural().at(self.ts.now()).from_altaz(alt_degrees=altaz.Alt.degrees, az_degrees=altaz.Az.degrees).radec(epoch=self.ts.now())

    def setPositionbyAltAz(self, altaz):
        #alt_angle and az_angle are "natural" references, not "translated"
        if self.Location is None:
            raise AstroException.LocationNotSet
        elif not self.isNorthAligned:
            raise AstroException.NotAligned
        else:
            t_radec = self.RaDecbyAltAz(altaz)
            self.EqPosition = Star( t_radec[0], t_radec[1], epoch=self.ts.now() )

    def updateEqPositionbyHorizontal(self):
        self.setPositionbyAltAz(self.HorizontalPosition_natural)

    def northAlign(self):
        if not DEBUG:
            if self.ser is None or not self.ser.is_open:
                raise AstroException.NotConnected

        if self.Location is None:
            raise AstroException.LocationNotSet
        if self.needsRewind:
            raise AstroException.NeedsRewind

        ra,dec,*_ = self.Location.natural().at(self.ts.now()).observe(Star(ra=Angle(degrees=0.0), dec_degrees=90.0)).radec(self.ts.now())
        self.EqPosition = Star(ra=Angle(degrees=ra._degrees + 180.0 if ra._degrees < 180.0 else ra._degrees - 180.0), dec_degrees=dec.degrees)

        self.HorizontalPosition_natural = self.apparent2AltAzCoordPair(self.altaz_natural())
        self.HorizontalPosition_translated = self.apparent2AltAzCoordPair(self.altaz_translated())

        self.isNorthAligned = True

    def Connect(self, port):
        if not DEBUG:
            if self.isConnected:
                raise AstroException.AlreadyConnected
            else:
                self.ser = Serial(port, 9600, timeout=5)

                self.ser.flushInput()
                self.ser.write(b"<Q>\n")
                print("Waiting for info from telescope controller...")

                s = self.ser.readline()

                if s == b'':
                    self.ser.close()
                    self.isConnected = False
                    raise AstroException.ConnectionFault
                    return
                else:
                    print( s )
                    self.isConnected = True
        else:
            self.isConnected = True

    def Disconnect(self):
        if not self.isConnected:
            raise AstroException.NotConnected
        if not DEBUG:
            if self.isConnected:
                self.ser.close()
        self.isNorthAligned = False
        self.isConnected = False

    def setLocation(self, x):
        assert isinstance(x, ObservationLocation)
        self.Location = x

    def jog(self, altincr_deg, azincr_deg):
        if not self.isConnected:
            raise AstroException.NotConnected
        if self.isNorthAligned:
            raise AstroException.NoJogWhenAligned

        #The jog command is not to be used when in 'North Aligned' state
        #It is at physical raw level in translated Alt Az coordinates

        altval = round(altincr_deg * self.AltMicroStepsPerDegree)
        azval = round(azincr_deg * self.AzMicroStepsPerDegree)
        jogcommandstr = '<:{:+07d};{:+07d}#>'.format( altval, azval )

        if not DEBUG:
            self.ser.write(b"<G>\n")
            self.ser.write( jogcommandstr.encode('utf-8') )
            for _ in range(0, 3):
                s = self.ser.readline()
                print( s.decode('utf-8'))
        else:
            print(b"<G>\n")
            print( jogcommandstr.encode('utf-8') )

    def move(self, altincr_natural_deg=0.0, azincr_natural_deg=0.0):
        if not self.isConnected:
            raise AstroException.NotConnected
        if self.Location is None:
            raise AstroException.LocationNotSet
        if not self.isNorthAligned:
            raise AstroException.NotAligned
        if self.needsRewind:
            raise AstroException.NeedsRewind

        CurrentAlt_natural, CurrentAz_natural, *_ = self.altaz_natural()

        t=self.Location.natural().at(self.ts.now()).from_altaz(alt_degrees=CurrentAlt_natural.degrees+altincr_natural_deg, az_degrees=CurrentAz_natural.degrees+azincr_natural_deg).radec(self.ts.now())
        self.GoTo( Star( t[0], t[1] ) )

    def GoTo(self, x):
        assert (isinstance(x, Star) or isinstance(x, VectorSum) or isinstance(x, ChebyshevPosition) )
        if not self.isConnected:
            raise AstroException.NotConnected
        if self.Location is None:
            raise AstroException.LocationNotSet
        if not self.isNorthAligned:
            raise AstroException.NotAligned
        if self.needsRewind:
            raise AstroException.NeedsRewind

        CurrentAlt_tr, CurrentAz_tr = (self.HorizontalPosition_translated.Alt, self.HorizontalPosition_translated.Az)
        TargetAlt_tr, TargetAz_tr, *_ = self.Location.translated().at(self.ts.now()).observe(x).apparent().altaz()
        TargetAlt_natural, TargetAz_natural, *_ = self.Location.natural().at(self.ts.now()).observe(x).apparent().altaz()

        if TargetAlt_natural.degrees < 0.0:
            raise AstroException.TargetInvisible

        if TargetAlt_tr.degrees < -5.0:
            raise AstroException.TargetNotAchievable

        GotoCommandStr = AltAzCoordPair(Alt=CurrentAlt_tr, Az=CurrentAz_tr).gotoCommand(AltAzCoordPair(Alt=TargetAlt_tr, Az=TargetAz_tr))
        print("Goto command: " + GotoCommandStr)

        if not DEBUG:
            self.GotoHandler(GotoCommandStr)

        self.setEqPosition( x )
        self.HorizontalPosition_translated = AltAzCoordPair(Alt=TargetAlt_tr, Az=TargetAz_tr)
        self.HorizontalPosition_natural = AltAzCoordPair(Alt=TargetAlt_natural, Az=TargetAz_natural)

    def GoToAltAz(self, x):
        assert isinstance(x, AltAzCoordPair)
        if not self.isConnected:
            raise AstroException.NotConnected
        if self.Location is None:
            raise AstroException.LocationNotSet
        if not self.isNorthAligned:
            raise AstroException.NotAligned
        if self.needsRewind:
            raise AstroException.NeedsRewind

        t = self.RaDecbyAltAz( x )
        self.GoTo(Star(t[0], t[1]))

    def GoToRaDec(self, x):
        assert isinstance(x, tuple) and len(x) == 2 and 0.0<=x[0]<=360.0 and -90.0<=x[1]<=90.0
        if not self.isConnected:
            raise AstroException.NotConnected
        if self.Location is None:
            raise AstroException.LocationNotSet
        if not self.isNorthAligned:
            raise AstroException.NotAligned
        if self.needsRewind:
            raise AstroException.NeedsRewind

        self.GoTo(Star(Angle(degrees=x[0]), dec_degrees=float(x[1]))) #Assuming ICRS coordinate frame


    def GotoHandler(self, CmdStr):
        self.ser.write(b"<G>\n")
        self.ser.write(CmdStr.encode('utf-8'))
        for _ in range(0, 2):
            s = self.ser.readline()
            print(s.decode('utf-8'))

        # Goto completion can take long and be beyond timeout value:
        while not (s := self.ser.readline()):
            print(".", end="")
        print("")
        print(s.decode('utf-8'))

    def SynctoRaDec(self, ra, dec, dt):
        self.setRaDec(ra, dec)

        ObservationTime = self.ts.utc(year=dt.year, month=dt.month, day=dt.day, hour=dt.hour, minute=dt.minute, second=dt.second)
        self.HorizontalPosition_translated = self.apparent2AltAzCoordPair(self.Location.translated().at(ObservationTime).observe(self.EqPosition).apparent().altaz())
        self.HorizontalPosition_natural = self.apparent2AltAzCoordPair(self.Location.natural().at(ObservationTime).observe(self.EqPosition).apparent().altaz())


    def trackingStart(self):
        if not self.isNorthAligned:
            raise AstroException.NotAligned
        elif self.isTracking:
            raise AstroException.AlreadyTracking
        else:
            self.updateEqPositionbyHorizontal()
            self.isTracking = True
            self.trackingStartTime=self.ts.now()
            self.needsRewind = True

    def apparent2AltAzCoordPair(self, x):
        return AltAzCoordPair( Alt=x[0], Az=x[1] )

    def trackingStopRewind(self):
        if not self.isNorthAligned:
            raise AstroException.NotAligned
        elif not self.isTracking:
            raise AstroException.NotTracking
        else:
            self.isTracking = False
            self.rewindTracking()
            #Current assumption is to rewind automatically when we stop tracking, so we just resume with the Alt, Az as frozen in trackingStart()
            #It is important to prohibit GoTo(), Move(), northAlign() while tracking
            #But if you want to find out Alt, Az before rewind (including the shift introduced by RA motor during tracked period),
            # the following lines would calculate it:

            #self.HorizontalPosition_natural = self.apparent2AltAzCoordPair(self.altaz_natural())
            #self.HorizontalPosition_translated = self.apparent2AltAzCoordPair(self.altaz_translated())


    def printTrackingStatus(self):
        if self.isTracking:
            print("Tracking is ON")
            print("Tracking since {0:.2f} minutes".format((self.ts.now().utc_datetime()-self.trackingStartTime.utc_datetime()).seconds/60.0))
        else:
            print("Tracking is OFF")
            if self.needsRewind:
                print("Tracking must be rewound before goto or re-alignment")

    def rewindTracking(self):
        if self.needsRewind:
            self.needsRewind = False

class ObservationLocation:
    def __init__(self, name, planet, lat_deg, lon_deg, elev_m=0.0 ):
        assert ( name is not None and
                lat_deg is not None and
                lon_deg is not None and
                isinstance(planet, VectorSum) and
                isinstance(lat_deg, float) and
                isinstance(lon_deg, float) and
                -90.0 <= lat_deg < 90.0 and
                -180.0 <= lon_deg <= 180.0 and
                isinstance( elev_m, float ) and
                0.0 <= elev_m <= 8882.0 )
        self.name = name
        self.latitude_degrees = lat_deg
        self.longitude_degrees = lon_deg
        self.elevation_m = elev_m
        self.planet = planet

        self.A = 57.3   #Longer base of trapezoid
        self.B = 7.0    #Shorter base of trapezoid
        self.C = 463    #Height of trapezoid
        self.Alpha0_rad = 2 * asin(self.A / (2 * (self.C + (self.B * self.C / (self.A - self.B)))))
        self.Alpha0_deg = 360.0 * self.Alpha0_rad / (2 * pi)

    # def HorizontalCoords(self, target):
    #     Target_app = target.apparent()
    #     TargetAlt, TargetAz, distance = Target_app.altaz(self.temperature_C, self.pressure_mbar)
    #     return AltAzCoordPair(TargetAlt, TargetAz)
    #
    def translated(self):
        return self.planet + wgs84.latlon( 0.0, self.longitude_degrees - E*self.Alpha0_deg )

    def translated_at(self, SecondsSinceTrackingStart):
        Alpha_deg = self.Alpha0_deg + (SecondsSinceTrackingStart / (23*60*60 + 56*60 + 4)) * 360.0
        return self.planet + wgs84.latlon( 0.0, self.longitude_degrees - E*Alpha_deg )

    def natural(self):
        return self.planet + wgs84.latlon( self.latitude_degrees, self.longitude_degrees )

    def __str__(self):
        return ("{0.name}: (lat_deg={0.latitude_degrees}, lon_deg={0.longitude_degrees}, elev_m={0.elevation_m})".format( self ))
