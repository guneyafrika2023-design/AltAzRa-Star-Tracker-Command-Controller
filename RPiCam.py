from os.path import join, exists
from pathlib import Path
from datetime import datetime, timedelta
import paramiko
import globals
import shutil
import msvcrt

class RPiCamException():
    class InvalidSetting(Exception):
        def __init__(self, what):
            self.message = f"{what} setting is not valid!"
    class NoRPi(Exception):
        def __init__(self):
            self.message = f"No connectable RPi!"
    class NoCamera(Exception):
        def __init__(self):
            self.message = f"No connectable camera!"
    class NotConnected(Exception):
        def __init__(self):
            self.message = f"You are not connected to SSH server!"
    class CaptureError(Exception):
        def __init__(self):
            self.message = f"Capture stdout does not include expected response or stderr is not empty!"
    class UserInterrupt(Exception):
        def __init__(self):
            self.message = f"Interrupted by user!"


class RPiCam():
    def __init__(self):
        self._ValidISOSettings = ["100", "200", "400", "800", "1600", "3200", "6400", "12800"]
        self._ValidShutterSpeeds = ["1", "2", "4", "8", "15", "20", "30"]
        self._ValidApertureSettings = ["2.8", "4", "5.6", "11", "16", "22"]

        self._CameraBaseFolder = globals.camera_folder_default

        self.CameraFolder = join(self._CameraBaseFolder, datetime.now().strftime("%Y-%m-%d"))

        self._hostname = "astroberry.local"
        self._username = "astroberry"
        self._password = "Tae1Eka2a"

        self.Command = {
            'test-RPi-connectivity':
                'pwd',
            'test-camera-connectivity':
                'gphoto2 --auto-detect',
            'capture-and-download':
                'gphoto2 --set-config-value /main/capturesettings/shutterspeed={shutter} --set-config-value /main/capturesettings/aperture={aperture} '
                '--set-config-value /main/imgsettings/iso={iso} --set-config-value imageformat="RAW + Large Fine JPEG" --set-config-value highisonr=Off --set-config eosremoterelease="Immediate" --wait-event=2000ms '
                '--set-config eosremoterelease="Release Full" --wait-event=250ms --capture-image-and-download '
                '--force-overwrite',
        }

        self._ISO = None
        self._ShutterSpeed = None
        self._Aperture = None

        self.ExpectedOutput = {
            'test-RPi-connectivity':
                '/home/astroberry',
            'test-camera-connectivity':
                'Canon EOS 6D',
            'capture-and-download':
                'Deleting file ',
        }

        self.Settings()
        # initialize the SSH client
        self._client = paramiko.SSHClient()
        # add to known hosts
        self._client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    def IsConnected(self):
        """
        This will check if the connection is still availlable.

        Return (bool) : True if it's still alive, False otherwise.
        """
        try:
            self._client.exec_command('pwd', timeout=5)
            return True
        except Exception as e:
            #print("Connection lost : %s" % e )
            return False

    def Connect(self):
        if not self.IsConnected():
            self._client.connect(hostname=self._hostname, username=self._username, password=self._password)

            for testcase in ['test-RPi-connectivity', 'test-camera-connectivity']:
                stdin, stdout, stderr = self._client.exec_command(self.Command[testcase])
                stdout_decoded = stdout.read().decode()
                err = stderr.read().decode()

                print(stdout_decoded)
                if err:
                    print("STDERR:\n**************\n", err)

                if err or not self.ExpectedOutput[testcase] in stdout_decoded:
                    self._client.close()
                    raise RPiCamException.NoCamera


    def Settings(self, iso:str="400", shutter:str="4", aperture:str="4"):
        if iso in self._ValidISOSettings:
            self._ISO = iso
        else:
            raise RPiCamException.InvalidSetting("ISO")

        if shutter in self._ValidShutterSpeeds:
            self._ShutterSpeed = shutter
        else:
            raise RPiCamException.InvalidSetting("Shutter Speed")

        if aperture in self._ValidApertureSettings:
            self._Aperture = aperture
        else:
            raise RPiCamException.InvalidSetting("Aperture")


    def CaptureAndDownload(self, subfolder:str="") -> (str, datetime):
        if self.IsConnected():
            stdin, stdout, stderr = self._client.exec_command(self.Command['capture-and-download'].format(shutter=self._ShutterSpeed, aperture=self._Aperture, iso=self._ISO))
            stdout_decoded = stdout.read().decode()
            err = stderr.read().decode()

            if err:
                print("STDERR:\n**************\n", err)
            if err or not self.ExpectedOutput['capture-and-download'] in stdout_decoded:
                raise RPiCamException.CaptureError

        else:
            raise RPiCamException.NotConnected
        FolderPlusSubfolder = join(self.CameraFolder, subfolder)
        if not exists(FolderPlusSubfolder):
            Path(FolderPlusSubfolder).mkdir(parents=True, exist_ok=True)

        FileNameBase = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        FullFileNameCr2 = join( FolderPlusSubfolder, FileNameBase+".cr2" )
        FullFileNameJpg = join( FolderPlusSubfolder, FileNameBase+".jpg" )

        self._sftp = self._client.open_sftp()
        self._sftp.get(remotepath="/home/astroberry/capt0000.cr2", localpath=FullFileNameCr2)
        self._sftp.get(remotepath="/home/astroberry/capt0001.jpg", localpath=FullFileNameJpg)

        print(FullFileNameCr2, FullFileNameJpg)

        if globals.DEBUG:
            shutil.copy2("\\Users\\murat\\AstroPictures\\DEBUG\\IMG_3881.JPG",  FullFileNameJpg)

        return FullFileNameJpg, datetime.utcnow()-timedelta(seconds=float(self._ShutterSpeed)/2+6)


    def SeriesCaptureAndDownload(self, howmany=1, alias=""):
        SeriesSubfolder = "Series_x"+str(howmany)+"_"+self._ShutterSpeed+"s_"+alias+"_"+datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

        for c in range(0, howmany):
            print(f"{c+1}/{howmany}:")
            self.CaptureAndDownload(SeriesSubfolder)
            if msvcrt.kbhit() and msvcrt.getch() == b'\x1b':
                raise RPiCamException.UserInterrupt
        return SeriesSubfolder

    def Disconnect(self):
        self._sftp.close()
        self._client.close()


if __name__ == "__main__":
    cam=RPiCam()
    cam.Settings(shutter="1", aperture="5.6", iso="100")
    cam.Connect()
    print(cam.CaptureAndDownload())
    print(cam.SeriesCaptureAndDownload(howmany=2, alias="orion cloud"))
    cam.Disconnect()
