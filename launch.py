import os, sys, oci, urllib.request, urllib.parse

SHAPE, OCPUS, MEM, NAME = "VM.Standard.A1.Flex", 2, 12, "dograh-server"
TOPIC = "dograh-oracle-abdur-9052"


def notify(msg, title, priority="default", tags=None):
    try:
        headers = {
            "Title": title.encode("utf-8"),
            "Priority": priority,
        }
        if tags:
            headers["Tags"] = tags
        req = urllib.request.Request(
            "https://ntfy.sh/" + TOPIC,
            data=urllib.parse.quote(msg).encode(),
            headers=headers,
            method="POST",
        )
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        print("notify failed:", e)


cfg = oci.config.from_file(os.path.expanduser("~/.oci/config"))
comp = cfg["tenancy"]

cc = oci.core.ComputeClient(cfg)
vn = oci.core.VirtualNetworkClient(cfg)
idc = oci.identity.IdentityClient(cfg)


done = [i for i in cc.list_instances(comp).data
        if i.display_name == NAME and i.lifecycle_state not in ("TERMINATED", "TERMINATING")]
if done:
    i = done[0]
    print("EXISTS:", i.id, i.lifecycle_state)
    if i.lifecycle_state == "RUNNING":
        for va in vn.list_vnic_attachments(comp, instance_id=i.id).data:
            print("PUBLIC IP:", vn.get_vnic(va.vnic_id).data.public_ip)
    sys.exit(0)

ads = [a.name for a in idc.list_availability_domains(comp).data]

vcns = [v for v in vn.list_vcns(comp).data if "dograh" in v.display_name]
if not vcns:
    print("NO VCN")
    notify("Run failed: no VCN named dograh-vcn found. Check the Oracle console.",
           "Oracle retry: setup problem", "high", "warning")
    sys.exit(1)
vcn = vcns[0]

subs = [s for s in vn.list_subnets(comp, vcn_id=vcn.id).data
        if not s.prohibit_public_ip_on_vnic]
if not subs:
    print("NO PUBLIC SUBNET")
    notify("Run failed: no public subnet in dograh-vcn.",
           "Oracle retry: setup problem", "high", "warning")
    sys.exit(1)
sub = subs[0]

imgs = cc.list_images(compartment_id=comp, operating_system="Canonical Ubuntu",
                      shape=SHAPE, sort_by="TIMECREATED", sort_order="DESC").data
imgs = [x for x in imgs if "24.04" in x.display_name] or imgs
img = imgs[0]

pub = open(os.path.expanduser("~/.oci/ssh_key.pub")).read().strip()

last_err = "none"
for ad in ads:
    print("trying", ad)
    try:
        inst = cc.launch_instance(oci.core.models.LaunchInstanceDetails(
            compartment_id=comp,
            availability_domain=ad,
            shape=SHAPE,
            display_name=NAME,
            shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(
                ocpus=OCPUS, memory_in_gbs=MEM),
            source_details=oci.core.models.InstanceSourceViaImageDetails(
                image_id=img.id, boot_volume_size_in_gbs=50),
            create_vnic_details=oci.core.models.CreateVnicDetails(
                subnet_id=sub.id, assign_public_ip=True),
            metadata={"ssh_authorized_keys": pub},
        )).data
        print("SUCCESS", inst.id)
        notify("SERVER CREATED! ID: " + inst.id,
               "Oracle: SERVER CREATED", "max", "tada")
        sys.exit(0)
    except oci.exceptions.ServiceError as e:
        last_err = str(e.code) + " - " + str(e.message)
        print(" ", e.code, "-", e.message)
    except Exception as e:
        last_err = str(e)
        print(" ", e)

print("no capacity this run")
notify("No capacity this run. Tried: " + ", ".join(ads) + "\nLast error: " + last_err,
       "Oracle: still trying", "high", "hourglass")
sys.exit(0)
