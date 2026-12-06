
from mininet.topo import Topo
from mininet.link import TCLink


class RingTreeTopo(Topo):

    def build(self):

        # Create eight OpenFlow switches
        for i in range(1, 9):
            self.addSwitch(
                f's{i}',
                dpid=f'{i:016x}',
                failMode='secure'
            )

        # Backbone ring links
        backbone = [
            ('s1', 's2'),
            ('s2', 's3'),
            ('s3', 's4'),
            ('s4', 's1')
        ]

        for src, dst in backbone:
            self.addLink(src, dst, cls=TCLink, bw=100)

        # Access switch uplinks
        for i in range(1, 5):
            self.addLink(
                f's{i}', f's{i+4}',
                cls=TCLink, bw=100
            )

        # Server connected to s5
        self.addHost('h9', ip='192.168.1.9/24')
        self.addLink('s5', 'h9', cls=TCLink, bw=100)

        # Six clients
        for i in range(1, 7):
            host = f'h{i}'
            switch = f's{6 + (i-1)//2}'

            self.addHost(
                host,
                ip=f'192.168.1.{i}/24'
            )

            self.addLink(
                switch, host,
                cls=TCLink, bw=100
            )


topos = {'mytree': RingTreeTopo}
