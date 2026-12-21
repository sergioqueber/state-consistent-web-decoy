"""Start just OpenCanary's HTTP service with the lab skin."""
from twisted.internet import reactor

from opencanary.config import Config
from opencanary.logger import getLogger
from opencanary.modules.http import CanaryHTTP


config = Config()
service = CanaryHTTP(config=config, logger=getLogger(config)).getService()
service.startService()
reactor.run()
